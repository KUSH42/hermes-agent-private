# Spec DA-J — Dead code / registry-drift sweep

**Status:** IMPLEMENTED
Owner: cross-cutting
Audit issues: L5, L9, new invariant gate (bindings closure)

> Revision note (pass 1): M17 was a false positive (action_peek_focused exists at
> tool_group.py:597). M19 was fixed in prior specs (SKN4-11/SKN5-3). L6 conflated
> two intentionally separate enum types (RendererKind vs ResultKind). L11 was a
> one-time first-run append, not a duplicate. Four dead-code sweep items were
> active code. All five retracted; spec scoped to real remaining work only.

---

## Problem

Three issues survive audit against current HEAD:

- **L5** `input/_history.py:29` — `_show_ghost_legend` sets
  `widget._ghost_legend_shown = True` **before** `show_legend("ghost")` is called.
  If `query_one(InputLegendBar)` raises (e.g., widget not yet mounted), the except
  swallows the error and the flag remains `True`, permanently suppressing the ghost
  legend for the session. Fix: move the flag assignment to after the successful call.

- **L9** `app.py:466–470` — `HermesApp.__init__` calls
  `delattr(AssistantNameplate, "app")` to clean up a class-level monkey-patch from
  "some pure unit tests." No test in the current suite sets `AssistantNameplate.app`
  at class level (`grep -rn "AssistantNameplate\.app\s*="` returns nothing). The
  guard is dead defensive code mutating a class descriptor at production runtime.
  Fix: remove the try/except block from app.py.

- **New gate: bindings closure** — No invariant ensures every
  `Binding("key", "action_name")` declared in a Widget BINDINGS list resolves to an
  `action_<action_name>` method on the same class or one of its bases. A typo or
  post-refactor rename silently no-ops. Add `test_bindings_resolve` to
  `test_invariants.py`.

---

## Issues Catalog

| ID  | Severity | File | Line | Status |
|-----|----------|------|------|--------|
| L5  | LOW  | `input/_history.py` | 29 | OPEN |
| L9  | LOW  | `app.py` | 466–470 | OPEN |
| GATE-1 | MED | `tests/tui/test_invariants.py` | — (new gate) | OPEN |

---

## Acceptance criteria

1. **Ghost-legend flag set after success.** In `_show_ghost_legend`,
   `widget._ghost_legend_shown = True` appears AFTER `show_legend("ghost")` on the
   next line inside the try block. A session where `InputLegendBar` is absent at
   query time must leave `_ghost_legend_shown` as `False`.

2. **`AssistantNameplate.app` hack removed.** Lines 463–470 of `app.py` (comment +
   try/except delattr block) are deleted. No test in the suite sets the class-level
   attribute, so no replacement fixture helper is needed.

3. **Bindings gate green.** `test_invariants.py::test_bindings_resolve` is added.
   It imports every Widget subclass in `hermes_cli.tui`, collects their BINDINGS, and
   asserts each action name maps to an `action_<name>` method on the class or one
   of its MRO bases. A synthetic widget with a misspelled action name must trip the
   gate.

---

## Non-goals

- Changing `write_tcss` first-run anchor placement (L11) — the current append-at-EOF
  with developer-review comment is intentional dev workflow.
- Unifying `RendererKind` and `ResultKind` cycles (L6 was retracted) — these are
  separate enums for separate widgets.
- Refactoring animation engine registry (M19 was retracted) — `_NON_CAROUSEL_ENGINES`
  is already the single source of truth per SKN4-11/SKN5-3.

---

## Files changed

### Modified
- `hermes_cli/tui/input/_history.py` — move `_ghost_legend_shown = True` (L5)
- `hermes_cli/tui/app.py` — delete lines 463–470 (L9)
- `tests/tui/test_invariants.py` — add `test_bindings_resolve` gate (GATE-1)

### New
- `tests/tui/test_da_j_fixes.py` — targeted tests for L5 + GATE-1 synthetic widget

---

## Implementation plan

1. **Fix L5** — `input/_history.py:29`: swap lines 29–30 (flag after call).
2. **Fix L9** — `app.py:463–470`: delete the comment + try/except delattr block.
3. **Add GATE-1** — `test_invariants.py`: add `test_bindings_resolve`.
4. **Add targeted tests** — `test_da_j_fixes.py`:
   - `TestGhostLegendFlag::test_flag_not_set_when_query_fails` — simulate absent
     `InputLegendBar`; assert `_ghost_legend_shown` remains `False`.
   - `TestGhostLegendFlag::test_flag_set_when_legend_shown` — simulate present
     `InputLegendBar`; assert `_ghost_legend_shown` becomes `True`.
   - `TestBindingsGate::test_synthetic_misspelled_action_fails` — verify gate trips
     on a Widget with `BINDINGS = [Binding("x", "missing_action")]`.
5. **Run targeted tests** — `test_invariants.py`, `test_da_j_fixes.py`.

---

## Test plan

| Step | Tests | Focus |
|------|-------|-------|
| 1 | `test_flag_not_set_when_query_fails` | L5: flag stays False on query failure |
| 2 | `test_flag_set_when_legend_shown` | L5: flag set True on success |
| 3 | `test_bindings_resolve` (invariant gate) | All BINDINGS resolve to methods |
| 4 | `test_synthetic_misspelled_action_fails` | Gate trips on bad action name |

Total new tests: 4 (3 in test_da_j_fixes.py + 1 in test_invariants.py)

---

## Risk assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| L9 removal breaks a test that sets class attr | Low | Med | grep confirms no such test exists |
| Bindings gate trips on dynamically-generated action methods | Med | Low | Gate uses `hasattr(cls, "action_" + name)` traversing full MRO |
| L5 fix changes observable behavior in edge tests | Low | Low | Flag change is one-line swap; existing tests pass or expose real bugs |
