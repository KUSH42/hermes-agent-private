# Spec DA-C — Tool-block state coverage (PENDING/REMOVED/CANCELLED/GENERATED)

Status: **IMPLEMENTED**
Owner: tool blocks / tool panel
Audit issues: C7, H24, H25, H26, M15, M16, M17

## Problem

Concept v3.7 added the `PENDING` and `REMOVED` phases, expanded `KIND` with
browser_*, and introduced two-tier stall escalation (concept §455: 5/30/90s).
Three independent state-transition tables each cover a different subset of
`ToolCallState`:

- `tool_group._recompute_group_state` (`tool_group.py:160-189`) — elides PENDING,
  GENERATED, REMOVED. Lingering PENDING children violate §834.
- `tool_blocks/_streaming.set_block_state` (`_streaming.py:971-1005`) — drops
  REMOVED and PENDING. REMOVED is terminal in `services/tools.py:88,95` but does
  not arm the settled timer or clear `_was_generated`.
- `tool_panel/layout_resolver.py:473-497` — CANCELLED falls into the
  "Unknown/future phase" else branch and silently maps to `DEFAULT` density.
- `tool_blocks/_streaming.py:727-728` — `StallLevelChanged` fires only on
  `NONE→SOFT` edge; SOFT→LIKELY→DEAD escalations are invisible to consumers.
- `tool_blocks/_streaming._auto_renderer_kind:1186-1200` folds TABLE/JSON/LOG/SEARCH
  to PLAIN; HERO eligibility (`_HERO_KINDS = {DIFF, JSON, TABLE}`) is unreachable
  from this path.
- `tool_group.py:611-613` silent 20-child recompute cutoff; concept budget is 100.

Note: `action_peek_focused` is implemented at `tool_group.py:583` — the BINDINGS
reference at line 486 is wired correctly; this item is resolved.

## Acceptance criteria

1. All three state tables enumerate **every** `ToolCallState` member; use a
   single shared enum exhaustiveness helper (`assert_exhaustive` returning
   `Never`) created as part of this spec.
2. `_recompute_group_state` returns `RUNNING` when any child is PENDING per
   §834; REMOVED contributes to the terminal set.
3. `set_block_state` handles REMOVED (terminal → arm settled timer, clear
   `_was_generated`) and PENDING (no settled timer; keep skeleton).
4. `layout_resolver` adds explicit CANCELLED branch (DENSITY = COMPACT per
   concept; HERO ineligible).
5. `StallLevelChanged` re-emits on every level change (NONE↔SOFT↔LIKELY↔DEAD);
   event carries `prev_level: StallLevel` and `new_level: StallLevel`. (LIKELY/DEAD
   microcopy strings already exist in `streaming_microcopy.py:101-103` — no new
   strings needed.)
6. `_auto_renderer_kind` preserves TABLE/JSON/LOG distinctly when the upstream
   ResultKind is known; only truly unrecognised kinds collapse to PLAIN.
7. 20-child recompute cutoff raised to 100; a separate `_recompute_lite` runs
   (header label only) below the cutoff so the user sees movement.
8. New invariant gate `test_invariants.py::test_tool_state_exhaustive`:
   AST walk of every match/if-chain on `ToolCallState` confirms every member is
   reached.

## Files Changed

**Modified:**
- `hermes_cli/tui/tool_blocks/_streaming.py` — fix `set_block_state` (REMOVED/PENDING
  branches), fix `StallLevelChanged` (all transitions), fix `_auto_renderer_kind`
- `hermes_cli/tui/tool_group.py` — fix `_recompute_group_state` (PENDING/REMOVED),
  raise 20→100 cutoff, add `_recompute_lite`
- `hermes_cli/tui/tool_panel/layout_resolver.py` — add CANCELLED explicit branch
- `tests/tui/test_invariants.py` — add `test_tool_state_exhaustive` gate

**New:**
- `hermes_cli/tui/tool_blocks/_exhaustive.py` — `assert_exhaustive` helper
- `tests/tui/test_tool_state_coverage.py` — parametrised state-table + stall tests

## Implementation Plan

1. **Create `_exhaustive.py`** in `hermes_cli/tui/tool_blocks/`:
   define `assert_exhaustive(x: Never) -> Never` with a runtime raise.

2. **Fix `_recompute_group_state`** (`tool_group.py:160-189`):
   - Add PENDING → group state = RUNNING (like STARTED/STREAMING).
   - Add REMOVED → group state = DONE/terminal (same as ERROR/CANCELLED).
   - Import and call `assert_exhaustive` in the else branch.

3. **Fix `set_block_state`** (`_streaming.py:971-1005`):
   - Add `PENDING` branch: no settled timer, keep `_was_generated`.
   - Add `REMOVED` branch: arm settled timer, clear `_was_generated`.
   - Add `assert_exhaustive` in else.

4. **Fix `layout_resolver`** (`layout_resolver.py:473-497`):
   - Add explicit `ToolCallState.CANCELLED` → `DensityTier.COMPACT`, HERO ineligible.
   - Add `assert_exhaustive` in else.

5. **Fix `StallLevelChanged`** (`_streaming.py:727-728`):
   - Change condition from one-edge check to `prev_level != new_level`.
   - Add `prev_level` and `new_level` fields to the `StallLevelChanged` event class.
   - Update all consumers that receive the event to use the new fields.

6. *(Microcopy — no action needed.)* LIKELY/DEAD stall strings already present at
   `streaming_microcopy.py:101-103`. Verify consumers pick them up after the
   `StallLevelChanged` event now carries `prev_level`/`new_level`.

7. **Fix `_auto_renderer_kind`** (`_streaming.py:1186-1200`):
   - `RendererKind` already has TABLE, JSON, LOG, DIFF, CODE, PLAIN members.
   - Fix the mapping logic to route `ResultKind.TABLE → RendererKind.TABLE`,
     `ResultKind.JSON → RendererKind.JSON`, `ResultKind.LOG → RendererKind.LOG`.
   - Only truly unrecognised `ResultKind` values fold to PLAIN.

8. **Raise cutoff + add `_recompute_lite`** (`tool_group.py:611-613`):
   - Change constant from 20 to 100.
   - Implement `_recompute_lite` that updates header label only (no full DOM walk).

9. **Add invariant gate** in `tests/tui/test_invariants.py`:
   - `test_tool_state_exhaustive`: AST-walk `_streaming.py`, `tool_group.py`,
     `layout_resolver.py` for `ToolCallState` match/if chains; assert every member
     is handled.

10. **Write `test_tool_state_coverage.py`**:
    - Parametrised: every `ToolCallState` × every state-table call site.
    - Group with one PENDING child → header label is "running".
    - Stall escalation NONE→SOFT→LIKELY→DEAD → three `StallLevelChanged` events.
    - 50-child group recompute runs to completion.

## Test plan

- Parametrised: every `ToolCallState` × every state-table call site (3 tables ×
  N states) — assert no `else`/default path is reached for a known state.
- Group with one PENDING child + N DONE children → header label is "running".
- Stall escalation NONE→SOFT→LIKELY→DEAD → three `StallLevelChanged` events with
  correct `prev_level`/`new_level` pairs.
- 50-child group recompute runs to completion (currently capped at 20).
- `test_tool_state_exhaustive` gate green after all state-table fixes.
