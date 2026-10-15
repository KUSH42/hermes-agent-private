# Tool Block Subsystem — MED + LOW + Concept v3.7 Remediation Spec

**Status:** IMPLEMENTED — Part A (e30b0c26a..e4a3fd807) + Part B (concept v3.7 doc, 48b427abc); 38+9+14 tests pass
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Audit `/home/xush/.hermes/audit_2026-05-16_tool_blocks.md` — all 10 MEDs (M-1..M-10), all 5 LOWs (L-1..L-5), all 12 CONCEPT-DOC-DRIFT items (CDD-1..CDD-12).
**Out of scope:** HIGHs (H-1, H-2, H-3). These are tracked separately because each is a contract gap large enough to warrant its own spec — see "Out of scope" section.
**Test file:** `tests/tui/test_tool_block_med_spec.py` (Part A) + concept-doc lint additions to `tests/tui/test_concept_doc_sync.py` (Part B); see split decision below.
**Estimated tests:** ~52 total (~38 Part A code + ~14 Part B doc lint) — split-eligible per "Split decision"
**Concept doc version bump:** v3.6.1 → **v3.7** (user-approved, post-freeze 2026-05-11)

---

## Summary

The 2026-05-16 tool-block audit produced 10 MED + 5 LOW code issues and 12
concept-doc drift items. This spec closes all 27 items in one logical
remediation pass. The concept-doc-drift items collectively force a v3.7
version bump because they introduce new PHASE values, new KIND values, new
error-taxonomy entries, a new HERO-eligibility rule, and a documented
two-tier stall escalation — all clause additions, not bug-fixes. The user
has explicitly approved the bump per CLAUDE.md "post 2026-05-11" policy.

The split decision below recommends executing this as **two paired specs
(MED-TB-A code; MED-TB-B concept v3.7)** because the combined test count
crosses the 30-test split threshold and the two halves can land on
independent merge cadences.

---

## Split decision

CLAUDE.md split criteria: "Estimated tests exceed ~35" → split before writing the body. This spec's tests come to ~52 (38 code + 14 doc lint/cross-ref). The split criteria are met, so this single document is structured as **two specs sharing one header for review continuity**:

| Sub-spec | Scope | Tests | Owns merge |
|----------|-------|-------|-----------|
| **MED-TB-A** (code) | M-1..M-10 + L-1, L-3, L-4, L-5 | ~38 | First. Concept doc not edited. |
| **MED-TB-B** (concept v3.7) | CDD-1..CDD-12 + L-2 | ~14 | Second. Lands only after A merges (so doc says only what code already supports). |

L-2 (RawTextRenderer→FallbackRenderer rename) is purely a doc cosmetic and
lives in B. L-4 (CLAUDE.md gate-list update) is a doc edit but to
CLAUDE.md, not concept.md — kept in A because it pairs with the IL gate
audit work.

Both halves share the **single source of truth for concept v3.7 changelog
entries** in §"Concept v3.7 — clause-level edit manifest" below. B
implements those edits. A may not edit `docs/concept.md`. A may not ship a
clause that contradicts §"Concept v3.7 — clause-level edit manifest";
contradictions become spec errata.

---

## Convergence impact (per CLAUDE.md "Tool block subsystem — definition of done")

Per CLAUDE.md, a v3.7 bump **re-opens convergence**:

- **Criterion (1) Invariant gates green** — new IL gates added by this spec must be added to `test_invariants.py` and pass. Existing IL gates must remain green.
- **Criterion (2) Concept doc unchanged** — this spec is the **only** path that edits `docs/concept.md` after v3.6.1. Once v3.7 ships, the 14-day clock restarts at 0.
- **Criterion (3) Targeted tests green** — Part A's new tests must pass on the six owner paths; no new skips/xfails.
- **Criterion (4) Audit ≤3 MED, 0 HIGH** — closing this spec drops the audit's MED count from 10 to ≤0 against the *new* v3.7 concept. The 3 HIGHs remain open until their own specs land; convergence cannot close until then.

A fresh audit must be run against the **v3.7** concept after both halves
land. The 14-day stable-clock restarts on the date Part B merges.

---

## Out of scope (the 3 HIGHs)

The audit's three HIGHs (H-1 PlanSyncBroker contract, H-2 COMPLETING phase
unused, H-3 stall threshold drift) are each independently large enough to
warrant their own spec:

- **H-1** is either a 200-line broker rewrite or a concept §ToolGroup/PlanSyncBroker rewrite — both are spec-sized decisions.
- **H-2** changes the PHASE transition model and ripples into every PHASE subscriber.
- **H-3** is a perception-budget decision (1.5s vs 5s) that needs UX call before code/doc reconciliation.

This spec documents pairing entries for H-1/H-2/H-3 in
§"Concept-doc-drift" (CDD-6, CDD-7) only to the extent that v3.7 captures
*today's reality*, not the post-HIGH-fix end state. CDD-6 and CDD-7 are
written as v3.7 entries that explicitly flag "subject to HIGH-spec
revision" so the doc doesn't lie. The fully-resolved versions land when
the three HIGH specs ship.

---

# PART A — Code remediation (MED-TB-A)

---

## M-1 — Regression tests: `streaming_kind_hint` absent from `_AXIS_FIELDS`

### Problem

`services/tools.py:104` defines `_AXIS_FIELDS`. Spec 38 §A1 **already removed**
`"streaming_kind_hint"` from the frozenset and from all production callers.
Current code: `frozenset({"state", "density", "kind", "user_kind_override", "error_category"})`.
No production code change is needed. This item adds **regression tests only** so a
future PR cannot silently restore the footgun.

Pairs with B's CDD-1: §SLR-3 note + §Coupling table row + §Redundant-signal table row all drop.

### Fix

No production code change. Add three regression tests (see Tests below).

### Tests (3)

- `test_axis_fields_excludes_streaming_kind_hint` — assert literal not in `_AXIS_FIELDS`
- `test_no_call_sites_for_streaming_kind_hint` — `ast`-walk all `.py` under `hermes_cli/tui/`; assert zero references to the string outside of test scaffolding
- `test_strict_mode_rejects_streaming_kind_hint_write` — `set_axis(view, "streaming_kind_hint", "shell")` with strict=True raises `AxisBusError`

---

## M-2 — Document PENDING + REMOVED in PHASE vocabulary OR remove from axis bus

### Problem

`services/tools.py:71-89` defines `ToolCallState.PENDING` and `REMOVED`; both are written via `_set_view_state(...)`. Concept §"The frame at a glance" line 73 and §Cube reachability (lines 510–528) do not list either value. The axis bus permits writes; subscribers receive them; the reachability matrix cannot describe them.

### Fix

Two viable directions; this spec picks **(a) document, don't remove**, because both are referenced in production code paths and removing them is itself a behaviour change:

(a) Document PENDING + REMOVED in §"The frame at a glance" PHASE row AND add reachability rows in §Cube reachability (concept edit — see B's CDD-2). On the code side: ensure `PENDING` and `REMOVED` writes never trigger renderer mounts (asserted via test) and that `REMOVED` archives the view-state without further `_set_axis` writes.

(b) Rejected: gating PENDING/REMOVED out of `set_axis` would force the
preemption path (services/tools.py:934-944) to mutate the view-state
through a back-channel, breaking concept §"User overrides" "axis bus is
the only path."

Code-side acceptance criteria:
- A new test verifies that `_set_view_state(view, REMOVED)` is followed by no further axis writes for that view-id.
- A new test verifies that PENDING never publishes a renderer-mount event (no entries in `view._mounted_renderers` after PENDING).

### Tests (4)

- `test_phase_pending_no_renderer_mount` — set state to PENDING; assert renderer registry was never queried for this view
- `test_phase_removed_archives_view_state` — set state to REMOVED; assert subsequent `set_axis(view, "kind", ...)` raises or is rejected
- `test_phase_removed_no_subsequent_axis_writes` — instrument `_axis_bus`; after REMOVED, count of writes for view-id is 0
- `test_terminal_states_includes_removed` — `_TERMINAL_STATES` contains REMOVED (regression guard). PENDING is intentionally NOT in `_TERMINAL_STATES` — it is a pre-allocation sentinel, not an end state; do not add it.

---

## M-3 — KIND vocabulary: surface browser_* kinds OR fold into existing

### Problem

`body_renderers/__init__.py:74-76` registers `BrowserNavigateRenderer`, `BrowserSnapshotRenderer`, `BrowserConsoleRenderer` — three KINDs not in concept's closed vocabulary. Concept treats KIND as closed-vocabulary (line 73). The renderers are first-class with their own row priority (placed before `JsonRenderer`).

### Fix

Pick **(a) surface the three new KINDs** (concept doc CDD-3 documents them). Reasoning: the three browser renderers render content shapes (snapshot tree, console log lines, navigate metadata) that are not equivalent to `json` or `log` at the channel level — they have distinct glyph and header chip semantics.

Code-side acceptance criteria:
- Add `KIND_BROWSER_NAVIGATE = "browser_navigate"`, `KIND_BROWSER_SNAPSHOT = "browser_snapshot"`, `KIND_BROWSER_CONSOLE = "browser_console"` constants (verify file location — likely `tool_blocks/constants.py` or `services/tools.py`).
- Each browser renderer currently has `.kind = ResultKind.JSON` (confirmed: browser_navigate.py:185, browser_snapshot.py:203, browser_console.py:139). Replace these three `.kind` assignments with the new constants so the axis bus carries the browser-specific KIND string. The `test_browser_renderers_publish_browser_kind` test should assert `renderer.kind == KIND_BROWSER_NAVIGATE` etc. (class attribute, not `can_render()` return value).
- `_AXIS_FIELDS` does not currently enumerate KIND values (KIND is free-string); no change needed there.

Pairs with B's CDD-3: §"The frame at a glance" KIND row + §Redundant-signal table rows.

### Tests (3)

- `test_browser_kinds_constants_present` — three constants exist and equal `"browser_navigate"`, `"browser_snapshot"`, `"browser_console"`
- `test_browser_renderers_publish_browser_kind` — each renderer's `.kind` class attribute equals its constant (e.g. `BrowserNavigateRenderer.kind == KIND_BROWSER_NAVIGATE`)
- `test_kind_vocabulary_closed_set_includes_browser` — if a closed-set guard exists (or after adding one), all three are members

---

## M-4 — Error category taxonomy: add ENOTDIR, EINVAL, TIMEOUT

### Problem

`services/error_taxonomy.py:8-18` defines `ENOTDIR`, `EINVAL`, `TIMEOUT`. Concept §"Error category taxonomy" (lines 869-875) lists `ENOENT, EACCES, ENETUNREACH, signal, usage, runtime, unknown/error` — missing three.

### Fix

Two-part:

1. Code: confirm each of the three categories has a recovery-hint mapping in `_collect_hints` (or equivalent). If any is missing recovery hints, add them per the taxonomy "Adding a category = appending to regex/exit-class table + recovery hints" rule. Suggested hints (subject to UX review during impl): `ENOTDIR → [r]etry, [e]dit-args`; `EINVAL → [e]edit-args`; `TIMEOUT → [r]etry`.
2. Pairs with B's CDD-4: §"Error category taxonomy" full enumeration in concept.

### Tests (3)

- `test_error_taxonomy_enum_complete` — enum has all 10 categories with no extras
- `test_error_taxonomy_recovery_hints_present` — every category yields ≥1 recovery hint from `_collect_hints` when `phase=ERR`
- `test_error_chip_emits_for_timeout` — given a TIMEOUT-classified stderr, the header chip text is `"TIMEOUT"` (not free-form)

---

## M-5 — Race-loser feedback (FC-2) on preemption

### Problem

`services/tools.py:934-944` preemption path calls `_terminalize_tool_view(..., terminal_state=REMOVED, ...)` and constructs the new view with no `feedback.flash(...)` between. Concept §"Preemption" step 2 (FC-2) explicitly requires the race-loser flash to fire before the winner enters STARTED. Motion-channel commitment is silently dropped.

### Fix

Insert a single feedback flash inside the preemption branch in `start_tool_call`, after `_terminalize_tool_view` and **before** the new view's `_set_view_state(..., STARTED)`. Channel: prefer per-block `tool-header::{preempted_call_id}`; fall back to app-level `hint-bar` if the per-block channel is not registered.

```python
# services/tools.py inside the preemption branch (after _terminalize_tool_view, before new-view construction)
try:
    self.app.feedback.flash(
        channel=f"tool-header::{tool_call_id}",
        message="preempted",
        tone="preempted",  # matches Tone.PREEMPTED = "preempted" at feedback.py:74
        priority=feedback.WARN,
    )
except KeyError:
    # KeyError: per-block channel not registered (race during early STARTED).
    # FeedbackService.flash raises KeyError(f"FeedbackService: channel {channel!r} not registered")
    # — see feedback.py:~403. Fall back to the always-registered hint-bar.
    self.app.feedback.flash(
        channel="hint-bar", message="preempted", tone="preempted",
        priority=feedback.WARN,
    )
```

The `Tone.PREEMPTED = "preempted"` constant already exists in
`services/feedback.py:74`; use the string value `"preempted"` (tones
are plain strings on the wire, not validated enums, but the canonical
spelling is the one in the enum). Do not introduce a new tone value.

### Tests (3)

- `test_preemption_fires_race_loser_flash` — start a tool view, preempt it; assert exactly one `flash(tone="preempted")` was emitted between the REMOVED transition and the new view's STARTED
- `test_preemption_flash_falls_back_to_hint_bar` — patch per-block channel registration off; assert hint-bar receives the flash
- `test_preemption_flash_priority_warn` — flash priority is WARN, not INFO

---

## M-6 — No-op flash on `t` / `D` keys

### Problem

`tool_panel/_actions.py:935-936` `_do_density_step` returns silently when `new_tier == current`. `action_cycle_kind:1011-1015` cycles without filtering ineligible kinds and never flashes when eligibility set has ≤1 entry. Concept §"Block-level key contract" lines 617, 619 require "flashes on no-op".

### Fix

Two edits:

1. `_do_density_step` — when `new_tier == current` (or no legal step exists), call `feedback.flash("hint-bar", "density: no legal step", tone="info", priority=NORMAL, key=HINT_KEY_DENSITY_CHANGE)` before the early return.
2. `action_cycle_kind` — compute eligible kinds via `BodyRenderer.accepts(...)` (per concept §"Block-level key contract" `t` row). If `len(eligible) <= 1`, fire `feedback.flash("hint-bar", "kind: no other choice", tone="info", priority=NORMAL, key=HINT_KEY_KIND_NOOP)` and return. Add a new constant `HINT_KEY_KIND_NOOP` alongside existing `HINT_KEY_*` constants.

### Behaviour table

| Key | State | Today | After fix |
|-----|-------|-------|-----------|
| `D` (density step) | already at min/max tier | silent return | flash "density: no legal step" |
| `t` (cycle kind) | 1 eligible kind | cycles silently or no-ops silently | flash "kind: no other choice" |
| `t` (cycle kind) | >1 eligible kinds | cycles to next | unchanged |

### Tests (4)

- `test_density_step_at_floor_flashes` — set tier to TRACE, press `D` down; assert one info flash with key HINT_KEY_DENSITY_CHANGE
- `test_density_step_at_ceiling_flashes` — set tier to HERO, press `D` up; assert one info flash
- `test_cycle_kind_single_eligible_flashes` — mock renderer set so only one kind accepts; press `t`; assert HINT_KEY_KIND_NOOP flash
- `test_cycle_kind_multiple_eligible_no_flash` — multiple eligible; press `t`; assert no info-flash, kind cycles

---

## M-7 — `retry_count` field on `ToolCallViewState`

### Problem

Concept §"Block-level key contract" `r` row (line 622) + v3.4 changelog M6 require `retry_count` on view-state with a `retry × N` chip and the rule that preemption-CANCELs do not increment. The field does not exist.

### Fix

1. Add `retry_count: int = 0` to `ToolCallViewState` (`services/tools.py:102-141`).
2. Increment **only** inside `action_retry` (user-initiated). Do not increment in `_terminalize_tool_view` or the preemption path.
3. Render `retry × {N}` chip in `tool_blocks/_header.py::_render_v4` when `retry_count > 0`. **Chip slot:** append as a tail segment in `_render_v4`'s tail-segment list immediately after the `("kind", ...)` segment (the kind-override caption introduced by A2) and **before** the `("trace_pending", ...)` segment. The retry chip is **subject to width-budget trimming** via `_resolver.trim_header_tail` — order it so it is dropped after kind-override but before duration/exit_code when width is tight. Microcopy rule applies (lowercase, no period). Concretely: `("retry", f"retry × {n}")` segment inserted at position [kind+1].

Note: post-A2 the v3.x header chips were migrated to `FooterPane`
(comment at `_header.py:413`). The retry chip per audit M-7 is a
**header-tail caption** following the kind-override pattern, not a
restored v3.x chip; it lives in the trim-eligible tail list, not in
FooterPane.

### Tests (4)

- `test_retry_count_default_zero` — new view-state has retry_count=0
- `test_retry_count_increments_on_user_retry` — call action_retry; field becomes 1, 2, 3
- `test_retry_count_not_incremented_by_preemption` — preempt a view; new view's retry_count starts at 0; old view's retry_count unchanged
- `test_retry_chip_renders_when_count_positive` — set retry_count=2; render header; assert "retry × 2" present

---

## M-8 — Group overflow chip + `child_render_cap`

### Problem

Concept §"Group overflow rule" lines 848-857 specifies per-tier caps (`HERO unbounded, DEFAULT 12, COMPACT 4, TRACE 0`) and an overflow chip `…+N more children · N_err errors · N_running running` with Enter-to-expand. Constants `GROUP_CAP_DEFAULT/COMPACT/TRACE` exist in `tool_panel/layout_resolver.py:48-50` but no caller consumes them. `ToolGroup.recompute_aggregate` mounts every child.

### Fix

1. In `ToolGroup.compose` (or `GroupBody.mount`):
   - Read `parent_tier` from `_view_state.density` (or resolver).
   - Compute `cap = GROUP_CAP_FOR_TIER[parent_tier]`.
   - Always-mount slice: all children with `phase == ERR` (promoted past the cap).
   - Cap-bounded slice: first `cap - len(err_children)` of remaining children.
   - Append focusable `Static` overflow chip at end when `len(remaining_after_cap) > 0`.
2. Overflow chip widget:
   - Text: `…+{N} more children · {N_err} errors · {N_running} running` (parts omitted when count==0).
   - Key handler: `Enter → group.expand_to_hero()` (sets group tier to HERO, re-composes).
3. Add an IL gate (`IL-GROUP-CAP-1`) that asserts `len(mounted_children) <= cap + len(err_children)` for any group.

### Behaviour table

| Tier | Cap | ERR children | Visible | Chip |
|------|-----|-------------|---------|------|
| HERO | ∞ | n | all | none |
| DEFAULT | 12 | 2 | 2 ERR + 10 non-ERR | shown if total > 12 |
| COMPACT | 4 | 0 | 4 non-ERR | shown if total > 4 |
| TRACE | 0 | 1 | 1 ERR | shown if total > 1 |

### Tests (5)

- `test_group_cap_default_applied` — group with 20 children at DEFAULT mounts 12
- `test_group_cap_err_children_promoted` — group with 14 normal + 2 ERR at DEFAULT mounts 2 ERR + 10 normal + chip
- `test_group_overflow_chip_text_full` — chip text matches format when all three counts > 0
- `test_group_overflow_chip_enter_expands_to_hero` — press Enter on chip; group tier becomes HERO; all children mount
- `test_il_group_cap_gate_passes` — invariant test imports IL-GROUP-CAP-1 and verifies it green

---

## M-9 — Skeleton glyph as named constant or il-exempt tag

### Problem

`tool_blocks/_streaming.py:112` defines `_SKELETON_GLYPH = "· · ·"` — a literal not present in `constants.py`/`_grammar.py` and not in concept Appendix DSR-3 glyph table. The DSR gate (IL-glyph-1) tolerates literals only with explicit `il-glyph-exempt` markers.

### Fix

Promote to constant. Add `GLYPH_SKELETON = "· · ·"` in `tool_blocks/constants.py` (alongside `GLYPH_BULLET`). Import in `_streaming.py` and reference from there. Update the DSR-3 appendix in concept (Part B / CDD also needed — list it under CDD-bonus or fold into CDD-3 area; see B's manifest).

### Tests (2)

- `test_glyph_skeleton_constant_exists` — `from tool_blocks.constants import GLYPH_SKELETON` succeeds and equals `"· · ·"`
- `test_streaming_skeleton_uses_constant` — `ast`-walk `_streaming.py`; the literal `"· · ·"` does not appear; `GLYPH_SKELETON` is referenced

---

## M-10 — `HERO_MAX_LINES` semantics decision

### Problem

`tool_panel/layout_resolver.py:37` has `HERO_MAX_LINES: 8` used as a HERO ineligibility ceiling. Concept §"HERO body height contract" line 128: "HERO ignores DEFAULT's ~12-row limit"; HERO is bounded only by viewport.

### Fix

Decision: **keep `HERO_MAX_LINES` and document it as a fourth HERO-eligibility precedence rule** (see B / CDD-10). Rename to `HERO_INELIGIBILITY_CEILING` so the semantics are self-documenting (`HERO_MAX_LINES` reads like a clamp; the actual use is "blocks taller than 8 rows are auto-demoted to DEFAULT because HERO's viewport-sized clamp would scroll off-screen with no recovery key").

**Important:** `HERO_MAX_LINES` lives inside the `THRESHOLDS: dict[str, int]` dict at `layout_resolver.py:34` — it is NOT a standalone module-level constant. The rename is a dict-key rename: `THRESHOLDS["HERO_MAX_LINES"]` → `THRESHOLDS["HERO_INELIGIBILITY_CEILING"]`. All callers use `THRESHOLDS["HERO_MAX_LINES"]` (confirmed: lines 449, 472 in layout_resolver.py). Update both call sites and the dict declaration.

Code-side:
- Rename dict key in THRESHOLDS; update the two call sites.
- Add a comment on the renamed key linking to concept §"HERO eligibility precedence" rule 4 (will exist after B lands).

### Tests (3)

- `test_hero_ineligibility_ceiling_constant_renamed` — `THRESHOLDS.get("HERO_MAX_LINES")` is None; `THRESHOLDS["HERO_INELIGIBILITY_CEILING"] == 8`
- `test_block_taller_than_ceiling_demoted_to_default` — synthesise a 10-row body; assert resolver chooses DEFAULT
- `test_block_within_ceiling_eligible_for_hero` — 6-row body, threshold met; resolver allows HERO

---

## L-1 — PlanSyncBroker docstring fix

### Problem

`services/plan_sync.py:20` docstring claims the broker owns `mark_plan_*` idempotency; guards actually live in `services/tools.py:720-748`.

### Fix

One-line docstring edit. Reword to: `Idempotency is enforced by each mark_plan_* method on ToolRenderingService.`

### Tests (1)

- `test_plan_sync_broker_docstring_attribution` — assert docstring contains "ToolRenderingService" and does not contain claim about broker-side guards

---

## L-3 — Deduplicate `_STREAMING_TIER_RENDERERS` and REGISTRY

### Problem

`body_renderers/__init__.py:113-127` (REGISTRY) and `:141-150` (`_STREAMING_TIER_RENDERERS`) spell out 8 renderer classes twice. Adding a 9th means editing both; missing one silently breaks O(1) lookup.

### Fix

Define `_STREAMING_TIER_RENDERERS = (Class1, Class2, ...)` first as canonical tuple. Build REGISTRY by unpacking: `REGISTRY = (*_PHASE_C, *_STREAMING_TIER_RENDERERS)` (verify the actual fixed prefix; current code may interleave).

### Tests (2)

- `test_registry_contains_all_streaming_renderers` — `set(_STREAMING_TIER_RENDERERS) <= set(REGISTRY)`
- `test_registry_no_streaming_duplicates` — REGISTRY has no class listed twice

---

## L-4 — CLAUDE.md IL gate list

### Problem

CLAUDE.md "Tool block subsystem — definition of done" enumerates `IL-1..IL-13, ILFooter-1, ILChip-1, ILMSG-1, ILLP-1/2, ILRZ-1, ILEX-1, ILTOK-1`. `test_invariants.py` contains additional gates (`IL-W1, IL-A1, IL-M1, IL-S1, IL-WRAP-1, IL-EX-2, IL-BR1/BR2, IL-EMO1, IL-TBF1/TBF2, IL-WARN1, IL-MSG-2`). The enumerated list is stale; the test file is the source of truth.

### Fix

Edit CLAUDE.md done-criteria section to: `Invariant gates green. tests/tui/test_invariants.py is the authoritative gate list; new gates are added there, not enumerated in this rule.` Drop the explicit gate enumeration.

This edit lives in `/home/xush/.hermes/hermes-agent/.claude/CLAUDE.md`.

### Tests (0 — doc-only edit)

Verification: manual `grep` post-edit confirms the enumeration is gone and the source-of-truth pointer is present. No automated test (CLAUDE.md is not code).

---

## L-5 — Plan sync `match` arm comment

### Problem

`services/plan_sync.py:35-45` `match new:` with no `case ToolCallState.COMPLETING` arm relies on `case _: pass` with comment "GENERATED, COMPLETING, REMOVED: no plan update". Relates to H-2 — if COMPLETING starts firing, the broker silently dispatches nothing.

### Fix

Hoist `COMPLETING` into its own `case ToolCallState.COMPLETING: pass  # no plan transition; classifier runs inline (see concept §PHASE→KIND)`. Same for PENDING and REMOVED (one case each, explicit comment). Default case removed or kept as `case _: raise AssertionError(f"unhandled phase: {new}")` for fail-loud.

### Tests (1)

- `test_plan_sync_match_explicit_arms` — `ast`-walk `on_view_state` in `PlanSyncBroker` (the match is at `plan_sync.py:35`); assert each `ToolCallState` member has a dedicated `case` arm; assert `case _:` either absent or raises

---

# PART B — Concept v3.7 doc bump (MED-TB-B)

This part contains **only** edits to `docs/concept.md`. No production code, no tests on production code. Tests in this part are concept-doc lint tests (cross-references, consistency).

## Concept v3.7 — clause-level edit manifest

The bump from v3.6.1 → v3.7 consists of the following clause-level edits. Each is enumerated so the implementer can apply them mechanically.

### Edit B-1 (pairs CDD-1) — Drop §SLR-3 references to `streaming_kind_hint`

- **§Coupling table line 492:** drop the trailing sentence `"A separate glyph-only signal (streaming_kind_hint) may update the header icon and chip during STREAMING — see note below."`
- **§Coupling table lines 497** (the "Note on streaming KIND hint (SLR-3)" paragraph): delete entirely.
- **§Redundant-signal table:** drop the SLR-3 row if present (search for "streaming_kind_hint").
- **Changelog v3.7 entry:** "SLR-3 retired — feature removed from production in Spec 38 §A1; concept now reflects."

### Edit B-2 (pairs CDD-2) — PHASE vocabulary additions

- **§"The frame at a glance" line 73 PHASE row:** update to `PENDING → GENERATED → STARTED → STREAMING → COMPLETING → {DONE, ERR, CANCEL, REMOVED}`. Add a parenthetical: `(PENDING is alloc-only; REMOVED is the post-preemption archive sentinel — neither publishes renderer events.)`
- **§Cube reachability:** add two rows:
  - `PENDING | ? only | none — pre-allocation, no widget mounted | KIND unresolved; tier irrelevant; no axis-bus events except the initial PENDING write.`
  - `REMOVED | (frozen at last value) | (frozen at last value) | Post-preemption archive. No further axis events. Subscribers must treat as read-only.`
- **Changelog v3.7 entry:** "PHASE vocabulary extended with PENDING (alloc-only) and REMOVED (preemption archive). Reachability rows added."

### Edit B-3 (pairs CDD-3) — KIND vocabulary: browser_* additions

- **§"The frame at a glance" line 73 KIND row:** append `, browser_navigate, browser_snapshot, browser_console`.
- **§Redundant-signal rule:** add three rows (one per browser KIND), each with the renderer's chosen glyph + chip + a11y label per current implementation.
- **§Body truncation contract:** add per-tier rules for browser_* if differ from `log`/`json`. If identical, add a single combined row noting equivalence.
- **Changelog v3.7 entry:** "KIND vocabulary extended with browser_navigate / browser_snapshot / browser_console — first-class kinds with distinct glyph and chip semantics."

### Edit B-4 (pairs CDD-4) — Error category taxonomy: ENOTDIR, EINVAL, TIMEOUT

- **§"Error category taxonomy" line 871:** replace the stderr-regex row enumeration with the complete 10-category list:
  `ENOENT, EACCES, ENOTDIR, EINVAL, ENETUNREACH, TIMEOUT, signal, usage, runtime, unknown/error`
- For each newly added category (`ENOTDIR`, `EINVAL`, `TIMEOUT`), document:
  - Trigger regex / exit-class summary (one line each).
  - Recovery hints surfaced.
- **Changelog v3.7 entry:** "Error taxonomy extended to 10 categories; ENOTDIR, EINVAL, TIMEOUT added with recovery-hint mappings."

### Edit B-5 (pairs L-2 / CDD-5) — RawTextRenderer → FallbackRenderer

- **§Failure modes (lines 602-606):** s/`RawTextRenderer`/`FallbackRenderer`/g.
- **§Confidence threshold and §Renderer dispatch contract:** same substitution.
- **§v3.6 changelog TBC-2/TBC-3 footnote:** drop (substitution made; footnote stale).
- **Changelog v3.7 entry:** "Cosmetic: RawTextRenderer→FallbackRenderer rename completed across §Failure modes / §Confidence threshold / §Renderer dispatch contract; v3.6 footnote dropped."

### Edit B-6 (pairs CDD-6 / partial H-1) — ToolGroup/PlanSyncBroker reality

This edit captures **today's reality** only. The full H-1 reconciliation is deferred to its own spec.

- **§"ToolGroup / PlanSyncBroker — the multi-block primitive":** prepend a "v3.7 NOTE" paragraph: `In current production, the rollup broker is tool_group.ToolGroup, not services/plan_sync.py::PlanSyncBroker. The clause below describes the intended contract; H-1 in spec /home/xush/.hermes/audit_2026-05-16_tool_blocks.md is the open reconciliation. Until H-1 lands, treat the 30ms-debounce and ≤5ms-aggregation-budget rows as aspirational, not enforced.`
- **Changelog v3.7 entry:** "ToolGroup/PlanSyncBroker clause flagged as drift-pending-H-1; current rollup lives in tool_group.ToolGroup."

### Edit B-7 (pairs CDD-7 / partial H-3) — Stall escalation two-tier

This edit captures today's two-tier reality only. Full H-3 reconciliation deferred.

- **§"Perception budgets" stall row (line 455):** split into two rows:
  - `Motion freeze (pulse switches to frozen) | ≥1.5s no chunks | motion channel`
  - `Stall microcopy escalation (chip 5s/30s/90s) | ≥5s no chunks | visual+glyph channels`
- **§"Stall is motion-only" line 199:** add a paragraph: `Two thresholds exist by design: MOTION_FREEZE_THRESHOLD_S=1.5 (motion channel pulse freeze) and STALL_SOFT_THRESHOLD_S=5.0 (microcopy escalation). H-3 in spec /home/xush/.hermes/audit_2026-05-16_tool_blocks.md tracks whether these should reconcile.`
- **Changelog v3.7 entry:** "Stall escalation documented as explicit two-tier (1.5s motion / 5s microcopy); H-3 tracks reconciliation."

### Edit B-8 (pairs CDD-8) — Group overflow rule, implementation status

Once Part A's M-8 lands, the clause becomes implementation-backed.

- **§"Group overflow rule" lines 848-857:** **no clause edits**; the implementation now matches. Drop any "to be implemented" footnote if present.
- **Changelog v3.7 entry:** "§Group overflow rule now implementation-backed via Part A M-8 (per-tier caps, ERR promotion, overflow chip with Enter-to-HERO)."

### Edit B-9 (pairs CDD-9) — Race-loser feedback implementation status

- **§"Preemption — a stale STREAMING block superseded" step 2:** no clause text changes; the implementation now satisfies the FC-2 commitment via Part A M-5.
- **Changelog v3.7 entry:** "§Preemption FC-2 now implementation-backed via Part A M-5."

### Edit B-10 (pairs CDD-10 / M-10) — HERO eligibility 4th rule

- **§"HERO body height contract" line 128 area:** add a 4th precedence rule:
  `4. Ineligibility ceiling — blocks whose body would exceed HERO_INELIGIBILITY_CEILING rows (8) are auto-demoted to DEFAULT. This is not a HERO clamp (HERO is still viewport-sized when chosen); it is an *eligibility* rule preventing blocks that would scroll off-screen with no recovery key from being promoted in the first place.`
- **Changelog v3.7 entry:** "HERO eligibility precedence extended with rule 4: ineligibility ceiling for over-tall bodies."

### Edit B-11 (pairs CDD-11) — `t`/`D` no-op flash clauses now backed

- **§"Block-level key contract" `t` row line 617 and `D` row line 619:** no clause text changes; implementation now satisfies "flashes on no-op" via Part A M-6.
- **Changelog v3.7 entry:** "§Block-level key contract t/D no-op flashes implementation-backed via Part A M-6."

### Edit B-12 (pairs CDD-12) — `retry_count` field documented

- **§"Block-level key contract" `r` row line 622:** add inline `(retry_count: int; preemption-CANCEL does not increment; rendered as 'retry × N' chip when N>0)`.
- **§"User overrides":** if the section enumerates view-state override fields, add `retry_count` to the list.
- **Changelog v3.7 entry:** "§Block-level key contract r-row now references concrete retry_count field; implementation-backed via Part A M-7."

### Edit B-13 — Glyph table addition for skeleton

- **Appendix DSR-3 glyph table:** add a row `· · · GLYPH_SKELETON pre-first-chunk placeholder affordance`.
- **Changelog v3.7 entry:** "DSR-3 glyph table extended with GLYPH_SKELETON; pairs Part A M-9."

### Edit B-14 — v3.7 changelog block (top-of-changelog)

Add a new top-of-changelog section:

```markdown
### v3.7 — 2026-05-16 — Audit 2026-05-16 closure (MED-TB-A + MED-TB-B)

Closes 10 MED + 5 LOW from `/home/xush/.hermes/audit_2026-05-16_tool_blocks.md`.
HIGHs (H-1 ToolGroup/PlanSyncBroker, H-2 COMPLETING, H-3 stall threshold) remain
open in separate specs; clauses CDD-6 and CDD-7 above flag this explicitly.

Vocabulary additions:
- PHASE: PENDING, REMOVED (B-2)
- KIND: browser_navigate, browser_snapshot, browser_console (B-3)
- Error taxonomy: ENOTDIR, EINVAL, TIMEOUT (B-4)
- Glyph: GLYPH_SKELETON (B-13)

Clause additions:
- HERO eligibility precedence rule 4 (B-10)
- Two-tier stall escalation row (B-7)

Implementation backfills (clause unchanged):
- Group overflow caps + chip (B-8 / Part A M-8)
- Preemption FC-2 flash (B-9 / Part A M-5)
- t/D no-op flashes (B-11 / Part A M-6)
- retry_count field + chip (B-12 / Part A M-7)

Cosmetic:
- SLR-3 streaming_kind_hint references removed (B-1)
- RawTextRenderer → FallbackRenderer (B-5)
```

---

## Part B tests (concept-doc lint, ~14 tests)

These tests live in `tests/tui/test_concept_doc_sync.py` (extend if exists, create otherwise). Each test reads `docs/concept.md` as a string and asserts a textual property.

- `test_concept_version_is_v3_7` — header / changelog top entry is v3.7
- `test_concept_phase_row_includes_pending` — line 73 PHASE row mentions PENDING
- `test_concept_phase_row_includes_removed` — same for REMOVED
- `test_concept_kind_row_includes_browser_navigate` — KIND row mentions browser_navigate
- `test_concept_kind_row_includes_browser_snapshot` — KIND row mentions browser_snapshot
- `test_concept_kind_row_includes_browser_console` — KIND row mentions browser_console
- `test_concept_error_taxonomy_lists_enotdir` — §Error category taxonomy contains ENOTDIR
- `test_concept_error_taxonomy_lists_einval` — same for EINVAL
- `test_concept_error_taxonomy_lists_timeout` — same for TIMEOUT
- `test_concept_no_rawtextrenderer_outside_changelog` — `RawTextRenderer` appears only inside changelog block (or not at all)
- `test_concept_no_streaming_kind_hint_outside_changelog` — same rule for `streaming_kind_hint`
- `test_concept_hero_eligibility_rule_4_present` — §HERO eligibility precedence text contains "Ineligibility ceiling"
- `test_concept_stall_two_tier_present` — §Perception budgets has both 1.5s and 5s stall rows
- `test_concept_glyph_skeleton_in_dsr3` — Appendix DSR-3 glyph table contains GLYPH_SKELETON

---

# Implementation order

1. **Part A first.** Code edits are independent of concept doc text. Concept doc is the source of truth — but only after the code it describes exists. (Per CLAUDE.md: "When implementation drifts from the doc, flag drift; don't edit silently.")
2. Within Part A:
   1. **M-1, L-1, L-3, L-5** — single-file, low-risk cleanups. No behaviour change. Land first.
   2. **M-9, M-10** — constant renames + glyph promotion. Touches a couple of files.
   3. **M-3, M-4** — vocabulary additions (KIND, error categories). No behaviour change, prepares ground for B.
   4. **M-2** — PHASE PENDING/REMOVED hardening (new tests gate that they don't trigger renderer mounts).
   5. **M-5, M-6, M-7** — feedback + flash wiring (preempt, no-op, retry chip).
   6. **M-8** — group overflow (largest behaviour change in Part A; isolated to ToolGroup).
   7. **L-4** — CLAUDE.md edit. Last because it depends on no new gates surfacing.
3. **Part B second.** Single PR that applies all 14 concept-doc edits (B-1..B-14) atomically with the v3.7 version bump. The doc-lint tests are added alongside.
4. **Re-run audit against v3.7.** Fresh reviewer. New audit file. Confirms 0 HIGH-from-this-spec, ≤3 MED (the 3 HIGHs remain visible; nothing new from this spec).
5. **Convergence clock.** 14-day stable-clock restarts on Part B merge date. CLAUDE.md done-criterion (2) "concept doc unchanged" begins counting from there.

---

# Test file layout

```python
# tests/tui/test_tool_block_med_spec.py — Part A (~38 tests)

class TestM1AxisFieldsCleanup: ...          # 3 tests (M-1)
class TestM2PhaseVocabulary: ...            # 4 tests (M-2)
class TestM3BrowserKinds: ...               # 3 tests (M-3)
class TestM4ErrorTaxonomy: ...              # 3 tests (M-4)
class TestM5PreemptionRaceLoserFlash: ...   # 3 tests (M-5)
class TestM6NoOpFlashes: ...                # 4 tests (M-6)
class TestM7RetryCount: ...                 # 4 tests (M-7)
class TestM8GroupOverflow: ...              # 5 tests (M-8) — includes IL gate
class TestM9SkeletonGlyph: ...              # 2 tests (M-9)
class TestM10HeroIneligibilityCeiling: ...  # 3 tests (M-10)
class TestL1BrokerDocstring: ...            # 1 test (L-1)
class TestL3RegistryDedup: ...              # 2 tests (L-3)
class TestL5PlanSyncMatchArms: ...          # 1 test (L-5)
# Total Part A: 38 tests (over the 35 split threshold — confirms split decision)

# tests/tui/test_concept_doc_sync.py — Part B (~14 new tests, extends file)
class TestConceptV37: ...                   # 14 tests (B-1..B-13 lint)
```

Note: total comes to ~52 tests when both halves land. The split is mandatory per CLAUDE.md "Estimated tests exceed ~35".

All Part A tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks. Group overflow tests (M-8) require a mounted ToolGroup widget; use the existing `_mount_group_with_children` helper in `tests/tui/test_tool_group.py` (verify name during implementation). All Part B tests read `docs/concept.md` as a string — no mounted widgets.
