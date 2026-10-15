# Tool Blocks — TB-H3 + TB-H4 viewport pressure axis & THRESHOLDS landing site

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** TB-H3 + TB-H4 (audit `audit_2026-05-03_tool_blocks.md`); concept `docs/concept.md` v3.6 §"Per-tier behavior contract" lines 365–383 + §"HERO eligibility precedence" lines 112–115
**Test file:** `tests/tui/test_layout_resolver_pressure.py` (new); extend `tests/tui/test_invariants.py`
**Estimated tests:** 17 (14 unit + 3 IL-11 invariants)
**Convergence:** Closes 2 of 4 P0 HIGHs blocking tool-block convergence DoD criterion 4. **These two findings are bundled because TB-H3 (pressure resolver) requires the THRESHOLDS dict from TB-H4 as its constants source — splitting them would require a synthetic stand-in dict.**

---

## Summary

Concept names a `THRESHOLDS` dict at `tool_panel/layout_resolver.py::THRESHOLDS` holding all quantitative tier constants, and defines a viewport-pressure axis (0.6 / 0.85 / 1.0 bands) that gates HERO eligibility, demotes siblings to COMPACT, and cascades to TRACE on oversubscribe. Neither exists. This spec creates the dict, adds a `pressure: float` input to `LayoutInputs`, threads pressure through `ToolPanel` from a single panel-level computation, branches `_compute_tier` on the bands, and adds an invariant gate (IL-11) so the contract cannot silently degrade again.

The two-pass fixed-point procedure (concept lines 375–381) lives at the **panel-level layout site**, not inside the resolver — the resolver remains pure (one block in → one tier out). The panel computes pressure, calls `resolve` for every block, recomputes pressure, and runs a second pass only if any block crossed a band boundary.

No new clauses, no new contract surfaces — every constant and every axis value is already named in v3.6.

---

## TB-H4 — Create `THRESHOLDS` landing site

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py` does not contain a `THRESHOLDS` symbol. Constants are scattered:

- `_HERO_MIN_BODY_ROWS` lives in `_actions.py:51` (wrong module per concept).
- `_DEFAULT_BODY_CLAMP = 12` is a module-level int in `layout_resolver.py:25` (right module, wrong shape).
- `_HERO_MAX_LINES = 8` is module-level (right module, wrong shape — should be in dict).
- `DEFAULT_HERO_MIN_WIDTH = 100` is module-level (right module, wrong shape).
- `COMPACT_SIBLING_CAP`, `LONG_CALL_THRESHOLD`, `LARGE_PAYLOAD_ROWS`, `MIN_HERO_VIEWPORT_ROWS`, `MIN_BLOCK_COLS`, `MIN_VIEWPORT_COLS` — **do not exist anywhere**.

Concept line 383 names a single dict as the canonical home. Without it, MED-1 (long-call promotion), MED-2 (group child cap), and TB-H3 (pressure bands) all need to invent ad-hoc constants.

### Fix

Add the dict at the top of `layout_resolver.py`, immediately after the `_HERO_KINDS` line (current line 24):

```python
# ---------------------------------------------------------------------------
# THRESHOLDS — single canonical home for tier quantitative constants
# (concept.md v3.6 §"Per-tier behavior contract" line 383).
#
# Read via `THRESHOLDS["KEY"]`. Do not introduce module-level duplicates;
# keep all integer thresholds here so a single grep finds every clause-bound
# value.
# ---------------------------------------------------------------------------

THRESHOLDS: dict[str, int] = {
    # HERO tier
    "HERO_MIN_BODY_ROWS":       5,    # min body rows for HERO eligibility
    "HERO_MAX_LINES":           8,    # max body rows before HERO is ineligible
    "HERO_MIN_WIDTH":         100,    # min cols for auto-promote (user override bypasses)
    "MIN_HERO_VIEWPORT_ROWS":  16,    # min terminal rows for any HERO at all

    # DEFAULT tier
    "DEFAULT_BODY_CLAMP":      12,    # rows shown before clamp kicks in

    # COMPACT tier
    "COMPACT_SIBLING_CAP":      4,    # max siblings shown at COMPACT before overflow chip

    # Group caps (TB-MED-2 lands here)
    "GROUP_CAP_DEFAULT":       12,
    "GROUP_CAP_COMPACT":        4,
    "GROUP_CAP_TRACE":          0,

    # Promotion thresholds (TB-MED-1 lands here)
    "LONG_CALL_THRESHOLD_S":    5,    # duration_s above which duration chip is promoted
    "LARGE_PAYLOAD_ROWS":     200,    # body rows above which linecount chip is promoted

    # Viewport gates
    "MIN_BLOCK_COLS":          40,    # block too narrow → placeholder
    "MIN_VIEWPORT_COLS":       24,    # viewport too narrow → degrade gracefully
}
```

**Migration of existing constants** (do this in the same patch):

- Delete `_DEFAULT_BODY_CLAMP = 12` (line 25). Update the only caller (`_clamp_for_tier` line 209) to read `THRESHOLDS["DEFAULT_BODY_CLAMP"]`.
- Delete `_HERO_MAX_LINES = 8` (line 23). Update `_compute_tier` (lines 304, 318) to read `THRESHOLDS["HERO_MAX_LINES"]`.
- Delete `DEFAULT_HERO_MIN_WIDTH = 100` (line 29). Update `_read_hero_min_width_config` (search for callers) to read `THRESHOLDS["HERO_MIN_WIDTH"]` as the fallback.
- Delete `_HERO_MIN_BODY_ROWS` from `tool_panel/_actions.py:51`. Update its single use site to read `THRESHOLDS["HERO_MIN_BODY_ROWS"]` (re-import from `layout_resolver` if needed).

**Public symbol.** `THRESHOLDS` is a public name (no underscore). Concept names it explicitly so external callers (tests, group-cap logic) read from it.

### Behavior table

No behavioural change from TB-H4 alone — this is constant relocation. Behaviour changes are TB-H3 below.

### Tests for TB-H4 (4)

In a new file `tests/tui/test_layout_resolver_pressure.py::TestThresholds`:

- `test_thresholds_dict_exists_and_is_public` — `from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS; assert isinstance(THRESHOLDS, dict)`
- `test_thresholds_has_all_concept_named_keys` — assert every key the concept names is present; the literal key set in the test must be: `{"HERO_MIN_BODY_ROWS", "HERO_MAX_LINES", "HERO_MIN_WIDTH", "MIN_HERO_VIEWPORT_ROWS", "DEFAULT_BODY_CLAMP", "COMPACT_SIBLING_CAP", "GROUP_CAP_DEFAULT", "GROUP_CAP_COMPACT", "GROUP_CAP_TRACE", "LONG_CALL_THRESHOLD_S", "LARGE_PAYLOAD_ROWS", "MIN_BLOCK_COLS", "MIN_VIEWPORT_COLS"}` — assert `set(THRESHOLDS.keys()) >= expected_keys`
- `test_no_module_level_duplicates` — `_DEFAULT_BODY_CLAMP`, `_HERO_MAX_LINES`, `DEFAULT_HERO_MIN_WIDTH` are not module-level in `layout_resolver`; use `import hermes_cli.tui.tool_panel.layout_resolver as mod` then `assert not hasattr(mod, "_DEFAULT_BODY_CLAMP")`, `assert not hasattr(mod, "_HERO_MAX_LINES")`, `assert not hasattr(mod, "DEFAULT_HERO_MIN_WIDTH")` (note: `dir()` skips leading-underscore names in some contexts — `hasattr` is unambiguous)
- `test_hero_min_body_rows_not_in_actions_module` — `_HERO_MIN_BODY_ROWS` no longer exists in `tool_panel/_actions`

---

## TB-H3 — Wire viewport pressure into the resolver

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:160-181` (LayoutInputs) and `:284-339` (`_compute_tier`):

`LayoutInputs` has no `pressure` field. `_compute_tier` only branches on phase, focus, user override, scroll, and body line count. The 0.6 / 0.85 / 1.0 viewport-pressure bands and the cascade-to-TRACE on oversubscribe (concept lines 365–373) and the HERO pressure gate (lines 112–115) **have no implementation**. Every non-focused block today stays at whatever tier its body-line-count buys, regardless of how full the viewport is.

### Fix

#### Part A — Resolver: accept and consume `pressure`

Add to `LayoutInputs` (around line 161-178):

```python
@dataclass(frozen=True)
class LayoutInputs:
    """Union of inputs the resolver needs across all 3 stages."""
    phase: "ToolCallState"
    is_error: bool
    has_focus: bool
    user_scrolled_up: bool
    user_override: bool
    user_override_tier: "DensityTier | None"
    body_line_count: int
    threshold: int
    row_budget: "int | None" = None
    kind: "ResultKind | None" = None
    parent_clamp: "DensityTier | None" = None
    width: int = 0
    user_collapsed: bool = False
    has_footer_content: bool = False
    is_streaming: bool = False
    # TB-H3: viewport pressure (rows_consumed_by_visible_blocks /
    # available_terminal_rows). 0.0 is "no pressure", 1.0 is "exactly full",
    # >1.0 is oversubscribed. Default 0.0 preserves prior behaviour for
    # call sites that have not yet been migrated.
    pressure: float = 0.0
    # TB-H3: terminal viewport rows (used to gate MIN_HERO_VIEWPORT_ROWS).
    # Default 999 (very tall) preserves prior behaviour.
    viewport_rows: int = 999
    # TB-H3: True when the block is below the fold (caller computes from
    # scroll position + block y-offset). Drives oversubscribe cascade.
    is_offscreen: bool = False
```

Modify `_compute_tier` so that the pressure gate is **encoded in `pressure_blocks_hero`** and consumed inside the COMPLETING/DONE branch that decides HERO auto-promotion. Concept `docs/concept.md` lines 112–115 ("HERO eligibility precedence") describe logical ordering: pressure gate first, threshold gate second, tie-break last. In the code this is realised by computing the three pressure-gate booleans upfront and consulting them inside the COMPLETING/DONE branch, not by a separate if-chain phase.

**Critical structural note:** the existing `elif has_focus: base = DensityTier.DEFAULT` branch must be **removed**. With it present, focused DONE blocks always get DEFAULT, making HERO unreachable for focused candidates at low pressure — contradicting behavior table row 3 and concept tie-break rule (docs/concept.md line 108). Focused blocks must fall through to the COMPLETING/DONE branch where `pressure_blocks_hero` correctly grants or denies HERO based on pressure band.

Restructure `_compute_tier` so HERO eligibility consults pressure (with `elif has_focus` removed):

```python
def _compute_tier(
    self, inp: LayoutInputs
) -> "tuple[DensityTier, Literal['auto', 'user', 'error_override', 'initial', 'parent_clamp']]":
    from hermes_cli.tui.services.tools import ToolCallState

    reason: Literal["auto", "user", "error_override", "initial", "parent_clamp"] = "auto"

    # Pressure gates (concept lines 112–115, 365–373). Computed early so
    # downstream HERO eligibility honours them.
    pressure_blocks_hero = (
        inp.pressure >= 0.6 and not inp.has_focus
    ) or (
        inp.pressure >= 0.85
    ) or (
        inp.viewport_rows < THRESHOLDS["MIN_HERO_VIEWPORT_ROWS"]
    )
    pressure_forces_compact = (
        inp.pressure >= 0.85 and not inp.has_focus and not inp.is_error
    )
    pressure_cascades_trace = (
        inp.pressure > 1.0
        and not inp.has_focus
        and inp.is_offscreen
        and not inp.is_error
    )

    if inp.is_error:
        base = DensityTier.DEFAULT
        reason = "error_override"
    elif pressure_cascades_trace:
        # ERR bypasses (already handled above). Cascade applies only to
        # off-screen, unfocused, non-error blocks.
        return DensityTier.TRACE, "auto"
    elif inp.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
        # Active streaming: show body as it arrives at DEFAULT regardless of
        # focus or pressure. No HERO during streaming (no stable body).
        base = DensityTier.DEFAULT
    elif inp.user_override and inp.user_override_tier == DensityTier.HERO:
        # User override beats the width gate but NOT the pressure gate when
        # pressure is hard (>=0.85). At soft pressure (>=0.6) the user wins;
        # the focused-only restriction is only an automatic-promote rule.
        if (
            inp.kind not in _HERO_KINDS
            or inp.body_line_count == 0
            or inp.body_line_count > THRESHOLDS["HERO_MAX_LINES"]
            or (inp.pressure >= 0.85 and not inp.has_focus)
        ):
            base = DensityTier.DEFAULT
        else:
            base = DensityTier.HERO
        reason = "user"
    elif inp.user_override and inp.user_override_tier is not None:
        base = inp.user_override_tier
        reason = "user"
    elif inp.user_scrolled_up:
        # User has scrolled up: hold at DEFAULT so body remains visible.
        # Focused blocks are exempt from pressure-cascade but not from this
        # explicit user action — scroll trumps focus.
        base = DensityTier.DEFAULT
    elif inp.phase in (ToolCallState.COMPLETING, ToolCallState.DONE):
        # Both focused and unfocused DONE/COMPLETING blocks may qualify for HERO.
        # Concept tie-break (docs/concept.md line 108): focused ▸ only ▸ first ▸
        # most-recent. The `pressure_blocks_hero` flag already incorporates the
        # focus-exemption at soft pressure (0.6–0.85 restricts HERO to focused;
        # ≥0.85 disables it entirely).
        want_hero = (
            inp.body_line_count > 0
            and inp.body_line_count <= THRESHOLDS["HERO_MAX_LINES"]
            and inp.kind in _HERO_KINDS
            and not pressure_blocks_hero
        )
        if want_hero and inp.width and inp.width < self._hero_min_width:
            # Auto-promote width gate. User override (handled above) bypasses
            # this, but auto-promote does not.
            want_hero = False
        if want_hero:
            base = DensityTier.HERO
        elif inp.body_line_count > inp.threshold:
            base = DensityTier.COMPACT
        else:
            base = DensityTier.DEFAULT
    else:
        # Unknown/future phase: safe default.
        base = DensityTier.DEFAULT

    # Hard pressure: force COMPACT on unfocused, non-error blocks.
    if pressure_forces_compact and base.rank < DensityTier.COMPACT.rank:
        base = DensityTier.COMPACT

    if (
        inp.parent_clamp is not None
        and not inp.is_error
        and inp.parent_clamp.rank > base.rank
    ):
        return inp.parent_clamp, "parent_clamp"
    return base, reason
```

#### Part B — Panel: compute pressure & run two-pass fixed-point

The two-pass procedure (concept lines 375–381) is a panel-level concern, not a resolver concern. Add to `ToolPanel` (search for the existing layout entry-point — likely a `_recompute_layout` or `_resolve_for_all_blocks` method; if no entry-point exists, add one to the controller that drives `resolver.resolve` per child). Ensure `import logging; _log = logging.getLogger(__name__)` exists at module level in the panel file — `_compute_viewport_pressure` logs at DEBUG.

```python
def _compute_viewport_pressure(self) -> tuple[float, int]:
    """Return (pressure, viewport_rows) per concept §Per-tier behavior contract.

    pressure = sum(visible_block.height) / max(1, screen.size.height)
    """
    try:
        viewport_rows = max(1, self.app.screen.size.height)
    except AttributeError:
        # screen is None before the app mounts (common in unit tests); 999
        # acts as "infinite viewport" so no pressure-induced tier change fires.
        _log.debug("_compute_viewport_pressure: screen not yet mounted, using sentinel")
        viewport_rows = 999
    rows_consumed = 0
    for block in self._iter_visible_blocks():
        rows_consumed += block.size.height if block.size else 0
    return rows_consumed / viewport_rows, viewport_rows


def _resolve_layout(self) -> None:
    """Two-pass fixed-point per concept lines 375–381.

    Pass 1: compute pressure, resolve each block, observe any band crossings.
    Pass 2: recompute pressure with pass-1 tiers; re-resolve only if any
    block crossed a band boundary in pass 1. Bounded at 2 passes — concept
    rule, not a heuristic.
    """
    pressure, viewport_rows = self._compute_viewport_pressure()
    bands_pre = _pressure_band(pressure)
    self._resolve_pass(pressure, viewport_rows)
    pressure2, viewport_rows2 = self._compute_viewport_pressure()
    if _pressure_band(pressure2) == bands_pre:
        return  # converged in one pass
    self._resolve_pass(pressure2, viewport_rows2)
```

The `_resolve_pass(pressure, viewport_rows)` method iterates over all visible blocks, constructs a `LayoutInputs` for each (threading in `pressure`, `viewport_rows`, and the per-block `is_offscreen` flag), calls `resolver.resolve(inputs)`, and applies the returned tier to the block widget. Its signature is:

```python
def _resolve_pass(self, pressure: float, viewport_rows: int) -> None:
    """Resolve tier for every visible block given the supplied pressure snapshot.

    Constructs LayoutInputs per block (adding pressure, viewport_rows,
    is_offscreen), calls self._resolver.resolve(inputs), and applies the
    returned DensityTier to each ToolCallBlock widget.
    """
    ...
```

Add the following **module-level** helper in `tool_panel/layout_resolver.py` (not inside the class — it is a pure function with no `self` dependency):

```python
def _pressure_band(pressure: float) -> int:
    """Map a pressure float to a coarse band index (0–3).

    Used by the two-pass fixed-point to detect band crossings between passes.
    Bands correspond to concept.md §"Per-tier behavior contract" crossing table
    (lines 370–373): < 0.6 → 0, 0.6–0.85 → 1, 0.85–1.0 → 2, >1.0 → 3.
    """
    if pressure < 0.6:
        return 0
    if pressure < 0.85:
        return 1
    if pressure <= 1.0:
        return 2
    return 3
```

Then thread `pressure`, `viewport_rows`, `is_offscreen` into every `LayoutInputs(...)` constructed in `_resolve_pass`. Existing call sites that pass `LayoutInputs(...)` with all-keyword args don't break thanks to defaulted fields.

**Mount-time / resize handling:** call `_resolve_layout` from the existing block-transition hook and the existing terminal-resize hook. Do not add new hooks; the concept names "every block transition or terminal resize" (line 367) and both already exist.

### Behavior table

| pressure | has_focus | is_offscreen | is_error | base would have been | New tier | Rule |
|---|---|---|---|---|---|---|
| 0.4 | F | F | F | HERO | HERO | < 0.6 → free |
| 0.7 | F | F | F | HERO | DEFAULT | 0.6–0.85 → HERO restricted to focused |
| 0.7 | T | F | F | HERO | HERO | focused candidates exempt |
| 0.9 | F | F | F | HERO | COMPACT | ≥0.85 → siblings forced to COMPACT |
| 0.9 | T | F | F | HERO | DEFAULT | ≥0.85 disables HERO entirely (concept line 113) |
| 0.9 | T | F | T | HERO | DEFAULT | ERR sets `base = DEFAULT` in the `is_error` branch (concept.md line 116: "The only override that bypasses these gates is PHASE = ERR (errors are loud)" means cascade/force-compact are bypassed, not HERO eligibility; errors are never promoted to HERO) |
| 1.2 | F | T | F | DEFAULT | TRACE | oversubscribe + off-screen + unfocused + non-err → cascade |
| 1.2 | F | F | F | DEFAULT | COMPACT | oversubscribe but on-screen → still forced COMPACT (≥0.85 rule) |
| 1.2 | T | T | F | HERO | DEFAULT | focused exempt from cascade; ≥0.85 still disables HERO |
| 1.2 | F | T | T | DEFAULT | DEFAULT | ERR bypasses cascade |
| 0.4 | F | F | F | DEFAULT, viewport_rows=10 | DEFAULT | viewport too short → HERO blocked by MIN_HERO_VIEWPORT_ROWS; pressure < 0.85 so no force-compact; low pressure never forces COMPACT |

### Invariant gate (IL-11)

Add to `tests/tui/test_invariants.py`:

```python
class TestIL11PressureGates:
    """IL-11: viewport pressure ≥ 0.85 + not has_focus must yield tier ≥ COMPACT
    (rank ≥ 2). Gates against silent regression of TB-H3."""

    def test_il11_high_pressure_unfocused_not_hero(self):
        # Build a LayoutInputs with pressure=0.9, has_focus=False,
        # phase=DONE, body_line_count=4, kind in _HERO_KINDS, is_error=False.
        # Call resolver._compute_tier(inp).
        # Assert returned tier is DensityTier.COMPACT or DensityTier.TRACE
        # (i.e., tier.rank >= DensityTier.COMPACT.rank).
        # Parameterise over [pressure=0.85, 0.9, 1.0, 1.2] to cover all
        # ≥0.85 values.
        ...

    def test_il11_focused_exempt_at_high_pressure(self):
        # Build LayoutInputs with pressure=0.9, has_focus=True,
        # phase=DONE, body_line_count=4, is_error=False.
        # Assert returned tier is DensityTier.DEFAULT (concept line 112:
        # "pressure ≥ 0.85 disables HERO entirely (focused block stays at DEFAULT)").
        # Specifically: must NOT be COMPACT or TRACE (focus exempts from force-compact).
        ...

    def test_il11_err_bypasses_cascade(self):
        # Build LayoutInputs with pressure=1.2, has_focus=False, is_offscreen=True,
        # is_error=True, phase=DONE.
        # Assert returned tier is DensityTier.DEFAULT (error blocks bypass cascade;
        # concept.md line 373: "ERR bypasses" the oversubscribe→TRACE cascade).
        # Must NOT be DensityTier.TRACE.
        ...
```

### Tests (10 for TB-H3)

In `tests/tui/test_layout_resolver_pressure.py::TestPressureBands`:

- `test_pressure_below_060_allows_hero` — DONE + DIFF + 4 lines, pressure=0.4 → HERO
- `test_pressure_060_blocks_unfocused_hero` — same inputs, pressure=0.7, has_focus=F → DEFAULT
- `test_pressure_060_focused_keeps_hero` — same, has_focus=T → HERO
- `test_pressure_085_disables_hero_even_focused` — pressure=0.9, has_focus=T → DEFAULT (concept line 113 "disables HERO entirely")
- `test_pressure_085_forces_unfocused_to_compact` — pressure=0.9, has_focus=F, body_lines=3 → COMPACT (would have been DEFAULT)
- `test_pressure_oversubscribe_cascades_offscreen_to_trace` — pressure=1.2, has_focus=F, is_offscreen=T → TRACE
- `test_pressure_oversubscribe_onscreen_stays_compact` — pressure=1.2, has_focus=F, is_offscreen=F → COMPACT (force_compact, no cascade)
- `test_err_bypasses_pressure_cascade` — pressure=1.2, has_focus=F, is_offscreen=T, is_error=T → DEFAULT
- `test_viewport_too_short_blocks_hero` — pressure=0.4, viewport_rows=10 < MIN_HERO_VIEWPORT_ROWS (16), DONE, body_lines=4, kind in _HERO_KINDS, has_focus=F → DEFAULT (HERO blocked by viewport gate; pressure < 0.85 so no force-compact)
- `test_user_override_hero_loses_to_hard_pressure` — user_override=T, user_override_tier=HERO, pressure=0.9, has_focus=F, phase=DONE, body_lines=4, kind in _HERO_KINDS → COMPACT (user override denied HERO by hard pressure in the override branch; then `pressure_forces_compact` bumps DEFAULT → COMPACT; assert tier == DensityTier.COMPACT)

In the same file, `TestTwoPassFixedPoint` (panel-level):

- (covered by TB-H4 tests + behaviour tests above; do not re-test the panel pass loop unless the panel-level entry-point is straightforward to mock — if not, defer to a follow-up integration test and note here. **Decision:** include only if panel mount is cheap; otherwise leave the two-pass loop covered by manual smoke + the resolver unit tests.)

---

## Implementation order

1. **TB-H4 first** — add `THRESHOLDS` dict; migrate the 4 existing constants; delete the old module-level names. Run `pytest tests/tui/test_layout_resolver_pressure.py::TestThresholds tests/tui/test_density_resolver.py` — should be green; this is pure relocation.
2. **TB-H3 resolver patch** — add fields to `LayoutInputs`; remove the existing `elif has_focus: base = DensityTier.DEFAULT` branch; restructure `_compute_tier` per Part A. Run the new pressure-band unit tests. **If the existing `_compute_tier` has an `elif has_focus` branch, confirm it is deleted — leaving it silently prevents HERO for all focused blocks.**
3. **TB-H3 panel patch** — add `_compute_viewport_pressure` + `_resolve_layout`; thread pressure into existing `LayoutInputs(...)` call sites in the panel layer. Run targeted: `pytest tests/tui/test_tool_panel.py tests/tui/test_density_resolver.py tests/tui/test_layout_resolver_pressure.py`.
4. **IL-11** — add to `test_invariants.py`. Run `pytest tests/tui/test_invariants.py`.
5. Smoke-check by `python3 -c "from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS, LayoutInputs; print(THRESHOLDS, LayoutInputs.__dataclass_fields__)"`.

---

## Test file layout

```python
# tests/tui/test_layout_resolver_pressure.py (new)

class TestThresholds:           # 4 tests for TB-H4 (constant relocation)
class TestPressureBands:        # 10 tests for TB-H3 (resolver behaviour)

# tests/tui/test_invariants.py (extend)

class TestIL11PressureGates:    # 3 invariant assertions, folded into IL-11
```

Total: **14 unit tests + 3 IL-11 invariants** = 17.

(Just under the 35-test split-criteria ceiling. Two-pass fixed-point integration test is intentionally out of scope to keep this in one spec; if it matters, file a follow-up.)

---

## Risk / rollback

- **Default values preserve prior behaviour:** `pressure: float = 0.0` and `viewport_rows: int = 999` mean every existing `LayoutInputs(...)` call site continues to produce the same tier as before. Migration of call sites can be incremental.
- **Constant relocation is grep-safe:** the migrated names are unique. Search before deleting:
  - `_DEFAULT_BODY_CLAMP` — should have one caller (`_clamp_for_tier`)
  - `_HERO_MAX_LINES` — two callers in `_compute_tier`
  - `DEFAULT_HERO_MIN_WIDTH` — one caller in `_read_hero_min_width_config`
  - `_HERO_MIN_BODY_ROWS` — one caller in `_actions.py`
- **Panel pass loop:** the two-pass logic could mis-converge on degenerate input (block sizes change between passes). Bounded at 2 passes per concept — concept guarantees this is enough for stable layouts; if it isn't, surface a `_log.warning("layout did not converge in 2 passes, pressure=%s", p)` rather than loop further.
- **Rollback:** TB-H4 is one file (`layout_resolver.py`) plus one constant deletion in `_actions.py`. TB-H3 is one file plus the panel-level method. Both are independently revertable.

---

## Out of scope (explicit)

- TB-MED-1 long-call / large-payload chip promotion — depends on `THRESHOLDS["LONG_CALL_THRESHOLD_S"]` and `["LARGE_PAYLOAD_ROWS"]` which TB-H4 lands. File separately.
- TB-MED-2 group `child_render_cap` overflow chip — depends on `THRESHOLDS["GROUP_CAP_*"]` which TB-H4 lands. File separately.
- Tests-perf bench (concept line 477 names `tests/perf/test_axis_budgets.py`; TB-LOW-1) — out of P0 scope.
