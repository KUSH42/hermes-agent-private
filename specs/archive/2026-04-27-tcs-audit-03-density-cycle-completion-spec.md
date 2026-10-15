# Tool Call System — Density Cycle Completion Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** H2, H3 from `feat/textual-migration` UX audit (2026-04-27)
**Test file:** `tests/tui/test_density_cycle_completion.py`
**Estimated tests:** 14

---

## Summary

`docs/concept.md` §Block-level keys (line 599–600, H5 v3.4) promises
`D` cycles `DEFAULT → COMPACT → TRACE → HERO → DEFAULT` with `Shift+D`
reverse, and pressure-forbidden tiers flash + skip silently. Today
`tool_panel/_actions.py:38` excludes TRACE from the cycle (with comment
justifying it as "diagnostic, alt+t opt-in"), and `_core.py:141` has no
`Shift+D` binding. This spec is **two-step**: first reconcile the
concept-vs-code drift on TRACE inclusion; then add Shift+D and
pressure-forbidden flash-and-skip semantics to whatever cycle is decided.

> **Decision required before implementation.** The TRACE-in-cycle question
> is a UX policy call, not a bug. See "Reconciliation" below — pick option
> A or B before writing code. Reviewer must mark this spec APPROVED only
> after the decision is recorded.

---

## Reconciliation — TRACE in `D` cycle

### Option A — concept wins; include TRACE in cycle

**Pro:** matches concept v3.4 H5 exactly; one cycle reaches all four tiers;
removes the `alt+t` keybinding which is ergonomically obscure (alt-prefixed
keys clash on some terminals and are not discoverable in help overlays).

**Con:** users hitting D rapidly cycle into TRACE and may not expect
"diagnostic" tier on the path; concept docs already justify TRACE as "deep
history" which is a normal tier, not diagnostic — the in-code comment
disagreeing with concept is itself the drift.

### Option B — code wins; concept gets exception

**Pro:** preserves existing behaviour; TRACE stays a diagnostic on
`alt+t`; cycle stays 3-tier and shorter.

**Con:** divergence from documented promise; help overlay must teach two
keys (D + alt+t); TRACE becomes second-class which contradicts its stable
role in the per-tier behaviour table.

### Recommendation

**Option A.** Concept describes TRACE as a normal density tier ("deep
history") not a diagnostic mode. The 4-tier cycle is the documented
contract. The `alt+t` binding (`action_density_trace`) is **retired**
(binding removed from `_core.py` BINDINGS, method kept for one release
but no longer exposed). The justification comment in `_actions.py:32–35`
predates concept formalization.

If reviewer chooses Option B, update concept §Block-level keys to add
"alt+t direct-to-TRACE; D cycles 3 tiers" and adjust §H5 changelog
accordingly. Either way, the chosen tier sequence becomes load-bearing.

**For the rest of this spec, all sections assume Option A.** Reviewer
either approves Option A or writes Option B alternates inline before
APPROVED.

---

## DC-1 — Add TRACE to forward cycle

### Problem

`tool_panel/_actions.py` — the local `cycle` tuple inside `_next_tier_in_cycle`
(line 38) and the docstring (lines 28–36) exclude TRACE. Concept §Block-level
keys (line 599) specifies `DEFAULT → COMPACT → TRACE → HERO → DEFAULT`.

```python
# current (line 38)
cycle = (DensityTier.DEFAULT, DensityTier.COMPACT, DensityTier.HERO)
```

### Fix

Promote the cycle to a module-level constant (imported once) and add TRACE:

```python
# _actions.py — module-level, after DensityTier import
from hermes_cli.tui.tool_panel.density import DensityTier

_DENSITY_CYCLE: tuple[DensityTier, ...] = (
    DensityTier.DEFAULT,
    DensityTier.COMPACT,
    DensityTier.TRACE,
    DensityTier.HERO,
)
```

Update `_next_tier_in_cycle` to use `_DENSITY_CYCLE` instead of the local
tuple. Remove the TRACE-excluded justification from the docstring (lines
28–36). Update `action_density_cycle` (line 155) to call `_next_legal_tier`
(introduced in DC-3) instead of `_next_tier_in_cycle` directly, so
pressure-forbidden skip logic applies to the forward direction too.

Remove the `alt+t` binding from `_core.py` BINDINGS (line 140). The
`action_density_trace` method body stays intact (kept as a no-keybind
fallback) but is no longer reachable by keyboard.

### Tests (3)

- `test_d_cycle_full_path` — start DEFAULT, call `_next_tier_in_cycle` 4×
  in sequence → COMPACT, TRACE, HERO, DEFAULT
- `test_d_cycle_from_trace_to_hero` — start TRACE → HERO
- `test_d_cycle_wraps` — start HERO → DEFAULT

---

## DC-2 — Add `Shift+D` reverse cycle

### Problem

`tool_panel/_core.py` BINDINGS (line 141) contains only `("D", "density_cycle", ...)`.
No reverse action exists. Concept line 600 — `Shift+D` cycles DENSITY tier
backward with the same skip semantics as forward.

### Fix

```python
# _core.py BINDINGS — replace existing D entry
Binding("D",       "density_cycle",         "Density ↓", show=False),
Binding("shift+d", "density_cycle_reverse", "Density ↑", show=False),
```

```python
# _actions.py
def action_density_cycle_reverse(self) -> None:
    """Shift+D — reverse density tier in cycle (concept H5 line 600)."""
    from hermes_cli.tui.tool_panel.density import DensityInputs, DensityTier
    from hermes_cli.tui.services.tools import ToolCallState

    requested = _next_legal_tier_static(self._resolver.tier, direction=-1,  # type: ignore[attr-defined]
                                        body_lines=self._body_line_count())  # type: ignore[attr-defined]
    self._user_collapse_override = True            # type: ignore[attr-defined]
    self._user_override_tier = requested           # type: ignore[attr-defined]
    self._auto_collapsed = False                   # type: ignore[attr-defined]
    _vs = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
    phase = _vs.state if _vs is not None else ToolCallState.DONE
    _vs_kind = getattr(_vs, "kind", None) if _vs is not None else None
    kind = _vs_kind.kind if _vs_kind is not None else None
    _size = getattr(self, "size", None)
    width = _size.width if _size is not None else 0
    inputs = DensityInputs(
        phase=phase,
        is_error=self._is_error(),                  # type: ignore[attr-defined]
        has_focus=False,
        user_scrolled_up=False,
        user_override=True,
        user_override_tier=requested,
        body_line_count=self._body_line_count(),    # type: ignore[attr-defined]
        threshold=0,
        row_budget=None,
        kind=kind,
        parent_clamp=self._parent_clamp_tier,       # type: ignore[attr-defined]
        width=width,
    )
    self._resolver.resolve(inputs)                  # type: ignore[attr-defined]
    if requested == DensityTier.HERO and self._resolver.tier != DensityTier.HERO:  # type: ignore[attr-defined]
        self._flash_header("hero mode unavailable", tone="warning")
    else:
        self._flash_header(self._resolver.tier.value, tone="info")  # type: ignore[attr-defined]
```

This mirrors the existing `action_density_cycle` pattern exactly — no focus
guard is added (forward cycle has none; adding one only to reverse would be
inconsistent).

```python
@staticmethod
def _prev_tier_in_cycle(current: DensityTier) -> DensityTier:
    try:
        idx = _DENSITY_CYCLE.index(current)
    except ValueError:
        return DensityTier.DEFAULT
    return _DENSITY_CYCLE[(idx - 1) % len(_DENSITY_CYCLE)]
```

### Tests (3)

- `test_shift_d_reverse_cycle` — start DEFAULT, call `_prev_tier_in_cycle`
  4× → HERO, TRACE, COMPACT, DEFAULT
- `test_shift_d_from_default_to_hero` — start DEFAULT, `_prev_tier_in_cycle`
  once → HERO (wrap-back)
- `test_shift_d_out_of_cycle_value_resets_to_default` — pass an unknown tier
  → DEFAULT returned (ValueError branch)

---

## DC-3 — Pressure-forbidden tiers flash + skip

### Problem

Concept line 599: "pressure-forbidden tiers (HERO under `pressure ≥ 0.85`
or `body_rows < HERO_MIN_BODY_ROWS`) flash + skip silently to next legal
tier." Today the cycle picks the next slot mechanically; if HERO is
pressure-forbidden, `action_density_cycle` flashes "hero mode unavailable"
but stays at the current tier rather than skipping to the next legal one.

**Note on pressure access:** The resolver (`ToolBlockLayoutResolver`) stores
only `.tier` and `.hero_min_width`; `pressure` is an input, not stored.
The row-count check is the only pre-resolvable constraint. The pressure
fallback (post-resolve "hero mode unavailable" flash) is retained as a
second gate — this does not need to change.

### Fix

Define row threshold as a module-level constant and a module-level pure
function (not a method, so tests can call it without a panel instance):

```python
# _actions.py — module-level
_HERO_MIN_BODY_ROWS: int = 5  # concept.md §H5 threshold
```

```python
def _is_hero_row_legal(body_lines: int) -> bool:
    return body_lines >= _HERO_MIN_BODY_ROWS


def _next_legal_tier_static(
    start: DensityTier,
    direction: int,
    body_lines: int,
) -> DensityTier:
    """Skip HERO if row-budget forbids it; flash once per skipped tier.

    direction: +1 = forward, -1 = reverse.
    Returns nearest legal tier in that direction; returns start if none found.
    Caller is responsible for the post-resolve pressure flash.
    """
    cycle = _DENSITY_CYCLE
    try:
        idx = cycle.index(start)
    except ValueError:
        return DensityTier.DEFAULT
    for _ in range(len(cycle)):
        idx = (idx + direction) % len(cycle)
        candidate = cycle[idx]
        if candidate != DensityTier.HERO or _is_hero_row_legal(body_lines):
            return candidate
        # HERO row-budget forbidden: skip and continue
    return start  # all tiers cycled; no legal target
```

The flash for a skipped HERO tier is emitted by the caller (the action
method) using `self._flash_header("hero mode unavailable", tone="warning")`
when the post-resolve check finds `self._resolver.tier != DensityTier.HERO`
— this is identical to the existing `action_density_cycle` pattern and
avoids adding a second flash path. The `_next_legal_tier_static` function
itself does **not** call flash; it is pure.

Update `action_density_cycle` to call `_next_legal_tier_static` instead of
`_next_tier_in_cycle`:

```python
# _actions.py — inside action_density_cycle (replaces line 157)
requested_tier = _next_legal_tier_static(
    self._resolver.tier, direction=+1,         # type: ignore[attr-defined]
    body_lines=self._body_line_count(),        # type: ignore[attr-defined]
)
```

### Behavior table

| Start   | Direction | HERO row-legal? | Result              | Post-resolve flash      |
|---------|-----------|-----------------|---------------------|-------------------------|
| COMPACT | forward   | yes             | TRACE               | none                    |
| TRACE   | forward   | yes             | HERO                | none                    |
| TRACE   | forward   | no (body=2)     | DEFAULT (skip HERO) | "hero mode unavailable" |
| DEFAULT | reverse   | no              | TRACE (skip HERO)   | "hero mode unavailable" |

### Tests (5)

- `test_hero_skipped_under_min_rows` — `_next_legal_tier_static(TRACE, +1, body_lines=2)` → DEFAULT
- `test_hero_legal_when_rows_sufficient` — `body_lines=10` → HERO returned
- `test_skip_wraps_to_default_forward` — same as above (verifying wrap direction)
- `test_no_legal_tier_returns_start` — monkeypatch `_is_hero_row_legal` to False; all other tiers unrestricted; TRACE returned unchanged
- `test_legal_path_no_skip` — HERO legal, normal forward from COMPACT → TRACE (no skip)

---

## DC-4 — Help overlay reflects new bindings

### Problem

`_actions.py::_collect_hints()` (line ~731) has one density-related entry:
`("alt+t", "trace")`. There is no `D` hint at all. After DC-1/DC-2, `D` and
`Shift+D` are the primary density controls and must appear in the hint row.
The `alt+t` entry must be removed (binding retired in Option A).
No density hint strings exist in `_footer.py` — all hint candidates live in
`_actions.py::_collect_hints()`.

### Fix

In `_collect_hints()` in `_actions.py`:
- Remove the `("alt+t", "trace")` entry.
- Add two new entries:

```python
# _actions.py — _collect_hints()
("D",       "density-cycle"),   # new — D key forward cycle
("shift+d", "density-back"),    # new — Shift+D reverse
```

Both labels honour microcopy contract: lowercase, hyphenated, ≤14 chars.

### Tests (3)

- `test_help_lists_d_and_shift_d` — F1 overlay text contains both keys
- `test_density_cycle_label_microcopy` — `"density-cycle"` is lowercase,
  hyphenated, ≤14 chars
- `test_density_back_label_microcopy` — `"density-back"` is lowercase,
  hyphenated, ≤14 chars

---

## Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_panel/_actions.py` | Add `_DENSITY_CYCLE`, `_HERO_MIN_BODY_ROWS`, `_is_hero_row_legal`, `_next_legal_tier_static`, `_prev_tier_in_cycle`; rewrite `_next_tier_in_cycle` to use `_DENSITY_CYCLE`; update `action_density_cycle`; add `action_density_cycle_reverse`; update hint candidates (DC-4) |
| `hermes_cli/tui/tool_panel/_core.py` | Add `shift+d` binding; remove `alt+t` binding (Option A) |
| `tests/tui/test_density_cycle_completion.py` | New file — 14 tests across 4 classes |
| `tests/tui/test_tool_panel_hint_pipeline.py` | Remove/update assertions on `("alt+t", "trace")` hint (retired in Option A) |

---

## Implementation Plan

1. **DC-1** — Add `_DENSITY_CYCLE` module-level constant and `_HERO_MIN_BODY_ROWS`
   to `_actions.py`; update `_next_tier_in_cycle` body to use `_DENSITY_CYCLE`;
   rewrite docstring; remove `alt+t` binding from `_core.py`.
2. **DC-2** — Add `_prev_tier_in_cycle` static; add `action_density_cycle_reverse`
   (mirrors `action_density_cycle` body exactly); add `shift+d` binding in `_core.py`.
3. **DC-3** — Add `_is_hero_row_legal` and `_next_legal_tier_static`; update
   `action_density_cycle` and `action_density_cycle_reverse` to call
   `_next_legal_tier_static` instead of `_next_tier_in_cycle`.
4. **DC-4** — Remove `("alt+t", "trace")` from `_collect_hints()`; add
   `("D", "density-cycle")` and `("shift+d", "density-back")`; update
   `test_tool_panel_hint_pipeline.py` assertions.
5. **Tests** — Write `tests/tui/test_density_cycle_completion.py` with all 14 tests.

---

## Test file layout

```python
# tests/tui/test_density_cycle_completion.py

class TestForwardCycle: ...              # 3 tests (DC-1)
class TestReverseCycle: ...              # 3 tests (DC-2)
class TestPressureForbiddenSkip: ...     # 5 tests (DC-3)
class TestHelpMicrocopy: ...             # 3 tests (DC-4)
# Total: 14 tests
```

All tests call module-level pure functions (`_next_legal_tier_static`,
`_prev_tier_in_cycle`, `_is_hero_row_legal`) or test hint candidate strings
directly — no app run or fake resolver required.

---

## Concept.md updates

If Option A approved: no concept change required (code is brought into
alignment).
If Option B approved: §Block-level keys row for D — append "(`D` cycles 3
tiers; `alt+t` direct-to-TRACE)"; v3.4 H5 changelog gets an addendum.
