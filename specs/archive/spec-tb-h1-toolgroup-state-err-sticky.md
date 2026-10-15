# Tool Blocks — TB-H1 ToolGroupState ERR-sticky aggregation

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** TB-H1 (audit `audit_2026-05-03_tool_blocks.md`); concept `docs/concept.md` v3.6 §"ToolGroup / PlanSyncBroker — the multi-block primitive" lines 821–832
**Test file:** `tests/tui/test_tool_group_state.py` (extend; create `TestERRSticky` class)
**Estimated tests:** 13 (10 unit tests in `TestERRSticky` + 3 IL-10 invariants in `test_invariants.py`)
**Convergence:** Closes 1 of 4 P0 HIGHs blocking tool-block convergence DoD criterion 4 (enumerated in `/home/xush/.hermes/tool_block_convergence_plan.md` and audit `audit_2026-05-03_tool_blocks.md`).

---

## Summary

`ToolGroupState` introduced a `PARTIAL` value that is not in the concept and uses `ERROR` instead of the concept's `ERR`. `_recompute_group_state` returns `PARTIAL` when both DONE and ERR children exist — directly violating the concept's stated rationale that "a 99/100-success plan with one error silently becomes" not-ERR. This spec collapses `PARTIAL` into `ERR`, renames `ERROR` → `ERR` to close the vocabulary drift, removes the four-state CSS branch in favour of two-state, and adds an invariant test (`IL-10`) plus a regression test class so the bug cannot return.

No new clauses, no new contract surfaces, no axis additions — fully compatible with the v3.6 freeze.

---

## TB-H1 — Restore ERR-sticky aggregation; collapse `PARTIAL`; rename `ERROR` → `ERR`

### Problem

`hermes_cli/tui/tool_group.py:243-276`:

```python
class ToolGroupState(StrEnum):
    PENDING   = "pending"
    RUNNING   = "running"
    DONE      = "done"
    PARTIAL   = "partial"     # ← not in concept
    ERROR     = "error"       # ← concept names this `ERR`
    CANCELLED = "cancelled"


def _recompute_group_state(children: list) -> ToolGroupState:
    ...
    if err and done:
        return ToolGroupState.PARTIAL    # ← violates ERR-sticky
    if err:
        return ToolGroupState.ERROR
    return ToolGroupState.DONE
```

Concept lines 821–826 (transition graph) and 829–831 (sticky rule, quoted in the audit) define a 5-state closed enum `{PENDING, RUNNING, DONE, ERR, CANCELLED}`. ERR is sticky once latched: any child reaching ERR transitions the group to ERR for the rest of its life, *regardless* of how many subsequent DONE children arrive. The `PARTIAL` branch is exactly the case the rule was written to prevent.

The downstream consumer at `tool_group.py:617`:

```python
self.set_class(self._group_state in (ToolGroupState.ERROR, ToolGroupState.PARTIAL), "--group-error")
```

…already treats both as the error CSS class, confirming the two states have no behavioural distinction in the rendering path either. `PARTIAL` is dead state surface masquerading as concept-meaningful.

### Fix

Three coordinated edits in `tool_group.py`:

1. **Enum rename + collapse.**
   ```python
   class ToolGroupState(StrEnum):
       PENDING   = "pending"
       RUNNING   = "running"
       DONE      = "done"        # all children DONE
       ERR       = "err"         # any child ERR (sticky once latched)
       CANCELLED = "cancelled"   # no ERR; ≥1 CANCEL; rest DONE/CANCEL
   ```
   `value` strings change (`"error"` → `"err"`, `"partial"` removed); audit log entries and any persisted state will see the new value.

2. **Aggregation function honours sticky rule.** Replace `_recompute_group_state` body with explicit 5-branch table that mirrors the concept transition graph. The function additionally takes `current_state` so terminal absorbing (LOW-6 from the audit, folded in here because the cost is one parameter) is enforced cheaply.

   **Naming disambiguation (important):** only `ToolGroupState` (the *group*-level enum) is being renamed in this spec. `ToolCallState` (the *child*-level PHASE enum used inside `_recompute_group_state` to inspect child states) is **not** renamed — its `.ERROR` member name stays unchanged. The rename is: `ToolGroupState.ERROR → ToolGroupState.ERR`. Implementers must not rename `ToolCallState.ERROR`.

   ```python
   _TERMINAL_GROUP_STATES = frozenset({
       ToolGroupState.DONE,
       ToolGroupState.ERR,
       ToolGroupState.CANCELLED,
   })

   def _recompute_group_state(
       children: list,
       *,
       current_state: ToolGroupState | None = None,
   ) -> ToolGroupState:
       """Derive group terminal state from child _view_state values.

       Implements concept §ToolGroup transition graph (lines 821–832) including
       sticky-ERR aggregation (829–831) and terminal absorbing (832).

       NOTE: `ToolCallState.ERROR` below refers to the child-level PHASE enum
       (not renamed). `ToolGroupState.ERR` is the group-level aggregate state
       (renamed from `ToolGroupState.ERROR` by this spec).
       """
       # Terminal absorbing: once latched, do not unwind on late events.
       if current_state in _TERMINAL_GROUP_STATES:
           return current_state

       raw_states = [
           getattr(getattr(c, "_view_state", None), "state", None)
           for c in children
       ]
       states = {s for s in raw_states if s is not None}
       if not states:
           return ToolGroupState.PENDING

       # ERR is sticky: any child ToolCallState.ERROR latches the group to
       # ToolGroupState.ERR regardless of sibling DONEs (concept lines 829–831).
       if ToolCallState.ERROR in states:
           return ToolGroupState.ERR

       terminal = {ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED}
       if not states <= terminal:
           if any(s in (ToolCallState.STARTED, ToolCallState.STREAMING,
                        ToolCallState.COMPLETING) for s in states):
               return ToolGroupState.RUNNING
           return ToolGroupState.PENDING

       # All children terminal, no ERR: CANCELLED if ≥1 CANCEL, else DONE.
       if ToolCallState.CANCELLED in states:
           return ToolGroupState.CANCELLED
       return ToolGroupState.DONE
   ```

3. **Caller update at `tool_group.py:610-617`:**

   The `set_class` call can raise `NoMatches` (or `AttributeError`) if the widget is not yet fully mounted. Catch only the narrow Textual `NoMatches` type and log at DEBUG — CSS state is decorative and a missed class during early mount is not an error. `NoMatches` is imported from `textual.css.query`.

   ```python
   from textual.css.query import NoMatches

   self._group_state = _recompute_group_state(children, current_state=self._group_state)
   try:
       self.set_class(self._group_state == ToolGroupState.DONE, "--group-done")
       self.set_class(self._group_state == ToolGroupState.ERR, "--group-error")
   except NoMatches:
       # Widget not fully mounted; CSS group-state class is decorative,
       # missed during early mount is harmless — next recompute will apply it.
       _log.debug("set_class skipped: ToolGroup not fully mounted (state=%s)", self._group_state)
   ```

**Out-of-scope (intentionally not folded in):** the `PG-1` plan-broker registration (covered by TB-MED-3 in the audit; would need a post-freeze concept doc note), and the `child_render_cap` overflow chip (TB-MED-2; depends on the THRESHOLDS landing site from the sibling spec).

### Behavior table

`current_state` column uses group-level `ToolGroupState` names; `Children's terminal states` column uses child-level `ToolCallState` names (ERROR, DONE, CANCELLED, STREAMING, etc.).

**Note on PENDING → ERR skip:** the concept transition graph (lines 821–825 of `docs/concept.md`) shows `RUNNING` as the canonical predecessor of `ERR`, but the aggregation function is a *derived* function — it does not enforce predecessor-ordering. If a child reaches `ToolCallState.ERROR` while the group has never left `PENDING` (e.g., all other children are still `PENDING`), the function correctly returns `ToolGroupState.ERR` directly. The transition graph is illustrative of the common path, not a guard on all input combinations. The sticky-ERR rule (any child ERROR → group ERR) is unconditional.

**Two-mechanism interaction:** ERR-sticky and terminal-absorbing work together but through different code paths. ERR-sticky (`ToolCallState.ERROR in states → ToolGroupState.ERR`) fires on every non-terminal recompute tick. Terminal-absorbing (`current_state in _TERMINAL_GROUP_STATES → return current_state`) fires at the top of the function, before any child inspection, and covers ERR as one of the three absorbing states. On the first tick that produces ERR, sticky fires. On all subsequent ticks, terminal-absorbing fires and short-circuits — sticky is never even evaluated again.

| Children's states (ToolCallState multiset) | current_state (ToolGroupState) | New state | Rule |
|---|---|---|---|
| `{}` | `PENDING` | `PENDING` | Empty → PENDING |
| `{STREAMING, ...}` | `PENDING` | `RUNNING` | Any non-terminal in-flight → RUNNING |
| `{DONE × 3}` | `RUNNING` | `DONE` | All terminal, no ERR/CANCEL → DONE |
| `{DONE × 99, ERROR × 1}` | `RUNNING` | `ERR` | **ERR sticky** — was wrongly returning PARTIAL |
| `{ERROR × 1, STREAMING × 1}` | `RUNNING` | `ERR` | ERR sticky even with siblings still running |
| `{ERROR × 1}` | `PENDING` | `ERR` | ERR sticky fires even from PENDING (no RUNNING prerequisite) |
| `{DONE × 2, CANCELLED × 1}` | `RUNNING` | `CANCELLED` | No ERR; ≥1 CANCEL → CANCELLED |
| `{DONE × 3}` | `ERR` | `ERR` | **Terminal absorbing** — late DONE does not unlatch |
| `{STREAMING × 1}` | `DONE` | `DONE` | Terminal absorbing |
| `{ERROR × 1}` | `CANCELLED` | `CANCELLED` | Terminal absorbing |

### Invariant gate (IL-10)

Add to `tests/tui/test_invariants.py`:

```python
class TestIL10ERRStickyAggregation:
    """IL-10: _recompute_group_state must return ERR (never PARTIAL, never DONE)
    for any child set containing ERROR, regardless of DONE / CANCELLED siblings."""

    def test_il10_no_partial_value_in_enum(self):
        from hermes_cli.tui.tool_group import ToolGroupState
        # Assert PARTIAL is gone and ERROR is renamed to ERR
        assert "PARTIAL" not in {s.name for s in ToolGroupState}
        assert "ERROR" not in {s.name for s in ToolGroupState}  # renamed to ERR
        assert ToolGroupState.ERR.value == "err"

    def test_il10_err_sticky_wins_over_done(self):
        # Build 99 DONE stubs + 1 ERROR stub via types.SimpleNamespace.
        # Call _recompute_group_state(children, current_state=ToolGroupState.RUNNING).
        # Assert result is ToolGroupState.ERR (not DONE, not any PARTIAL residue).
        from hermes_cli.tui.tool_group import ToolGroupState, _recompute_group_state
        from hermes_cli.tui.services.tools import ToolCallState
        import types
        done_child = types.SimpleNamespace(_view_state=types.SimpleNamespace(state=ToolCallState.DONE))
        err_child = types.SimpleNamespace(_view_state=types.SimpleNamespace(state=ToolCallState.ERROR))
        children = [done_child] * 99 + [err_child]
        result = _recompute_group_state(children, current_state=ToolGroupState.RUNNING)
        assert result is ToolGroupState.ERR

    def test_il10_terminal_absorbing_done(self):
        # Build a STREAMING child stub via types.SimpleNamespace.
        # Call _recompute_group_state([streaming_child], current_state=ToolGroupState.DONE).
        # Assert result is ToolGroupState.DONE (terminal absorbing; STREAMING does not re-open).
        from hermes_cli.tui.tool_group import ToolGroupState, _recompute_group_state
        from hermes_cli.tui.services.tools import ToolCallState
        import types
        streaming_child = types.SimpleNamespace(_view_state=types.SimpleNamespace(state=ToolCallState.STREAMING))
        result = _recompute_group_state([streaming_child], current_state=ToolGroupState.DONE)
        assert result is ToolGroupState.DONE
```

### Tests (10)

In a new `tests/tui/test_tool_group_state.py::TestERRSticky` class (or extend an existing test_tool_group file if one exists; check first, do not duplicate):

- `test_enum_has_no_partial_member` — `"PARTIAL" not in {s.name for s in ToolGroupState}`
- `test_enum_uses_err_not_error` — `ToolGroupState.ERR.value == "err"`; old `ERROR` attr does not exist
- `test_empty_children_returns_pending` — `_recompute_group_state([])` → `PENDING`
- `test_all_done_returns_done` — three DONE-state stubs → `DONE`
- `test_one_err_among_dones_returns_err` — 99 DONE + 1 ERR → `ERR` (was `PARTIAL`; regression fence for the bug)
- `test_one_err_with_streaming_returns_err` — call with `current_state=ToolGroupState.RUNNING` (not terminal, so sticky fires), children `{ToolCallState.ERROR, ToolCallState.STREAMING}` → `ERR`. Must pass `current_state=RUNNING` so the test exercises ERR-sticky (not terminal absorbing).
- `test_done_plus_cancelled_returns_cancelled` — 2 DONE + 1 CANCEL, no ERR, `current_state=RUNNING` → `CANCELLED`
- `test_terminal_absorbing_done_then_late_streaming` — `current_state=DONE`, children become `{STREAMING}` → still `DONE`
- `test_terminal_absorbing_err_then_late_done` — `current_state=ERR`, children become `{DONE × 5}` → still `ERR`
- `test_caller_set_class_uses_only_err_branch` — call `_recompute_group_state` directly with children containing `ToolCallState.ERROR` and `current_state=None`; assert result is `ToolGroupState.ERR` and that `ToolGroupState` has no member named `PARTIAL`. No Pilot mount required; verify the enum result directly.

All tests use `types.SimpleNamespace` to fake child widgets with `_view_state.state`. No mounted DOM required for any test in this class.

---

## Implementation order

1. Rename `ERROR` → `ERR` and delete `PARTIAL` (enum edit) — this is the breaking change; do first so all subsequent edits compile against the new names.
2. Replace `_recompute_group_state` body with the table above, add `current_state` parameter.
3. Update callers (`tool_group.py:612, 617`) to pass `current_state` and to drop the `(ERROR, PARTIAL)` tuple.
4. Add IL-10 to `tests/tui/test_invariants.py`.
5. Add `TestERRSticky` test class.
6. Run `pytest tests/tui/test_tool_group_state.py tests/tui/test_invariants.py` (do NOT run the full TUI suite — see project CLAUDE.md).

---

## Test file layout

```python
# tests/tui/test_tool_group_state.py (new file or extend existing)

class TestERRSticky:        # 10 tests above
    ...

# tests/tui/test_invariants.py (extend)

class TestIL10ERRStickyAggregation:   # 3 invariant assertions; folded into IL-10
    ...
```

Total: **10 unit tests + 3 IL-10 invariants** = 13.

---

## Risk / rollback

- **Breaking enum value:** any persisted state or audit JSONL referring to `"partial"` or `"error"` becomes unrecognised. Search `/home/xush/.hermes/sessions/`, `/home/xush/.hermes/state.db*`, and event log readers for these values before merging. Likely candidates: `keystroke.jsonl`, session JSONLs, audit-replay tooling. If hits exist, add a one-time migration mapping `{"partial": "err", "error": "err"}` at the read site.
- **CSS:** `--group-error` class is unchanged; `--group-partial` is not introduced. No `hermes.tcss` edit needed.
- **Rollback:** revert is a single-file patch on `tool_group.py` plus the test deletions. No data migration needed.
