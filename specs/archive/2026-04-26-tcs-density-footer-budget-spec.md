# Tool Calls — Density Footer Budget + Drop-Order Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration` (post-DR merge — `DensityResolver` lives in `hermes_cli/tui/tool_panel/density.py`)
**Addresses:** TCS audit 2026-04-26 issues Y-1 (footer binary visibility), Y-2 (COMPACT drop-order sacrifices primary summary). Knock-ons for Y-3/Y-4 are owned by `2026-04-26-tcs-polish-pass-spec.md`.
**Test file:** `tests/tui/test_tool_density_footer_budget.py`
**Estimated tests:** 36 (39 cases including parametrize)

---

## Summary

Move 1 (`DR-1..DR-5`, commit `aee5a465a`) shipped a single `DensityResolver` that owns the auto-collapse decision. Two gaps remain:

1. **Footer is still binary** — `FooterPane._refresh_visibility` (`tool_panel/_footer.py`) maps tier → `display: none | block`. COMPACT hides the entire footer, including the `exit` chip, stderr tail, retry hint, and artifact row. The header tail compensates with chips, but the same width pressure that triggers COMPACT also drops `hero` from the header tail (gap 2), so the user sees an iconified header carrying no result information.
2. **Single drop-order list** — `tool_blocks/_header.py::_DROP_ORDER` is one ordering used for both DEFAULT and COMPACT tiers. Under width pressure in COMPACT, `hero` is dropped before `chevron`, `duration`, `stderrwarn`, `remediation`, even though `hero` *is* the primary summary chip ("modified app.py", "found 7 matches"). The audit explicitly flags this as Y-2.

This spec:

- Adds `LayoutDecision` (a frozen dataclass) and `DensityResolver.resolve_full()` (a new method beside the existing `resolve()`) so the panel can read both `tier` and `footer_budget` from a single resolve call.
- Extends `DensityInputs` with two new fields (`has_footer_content: bool`, `user_collapsed: bool`) — consumed only by the budget computation, leaving tier computation untouched.
- Replaces `FooterPane.set_density(tier)` with `set_budget(budget: int)` that renders subrows against a row budget. The old `set_density` becomes a thin compatibility shim used by tests during migration.
- Splits `tool_blocks/_header.py::_DROP_ORDER` into `_DROP_ORDER_DEFAULT` (current ordering, unchanged) and `_DROP_ORDER_COMPACT` (new ordering that preserves `hero`). `trim_tail_for_tier` selects by tier.
- Wires the new `LayoutDecision` through `tool_panel/_core.py::ToolPanel._on_tier_change` and a new sibling `_apply_decision()`, using only public resolver API.

No new files. Every change lands in `density.py`, `_footer.py`, `_core.py`, or `tool_blocks/_header.py`.

---

## Pre-flight: existing surface (verified on `fork/feat/textual-migration`)

```
hermes_cli/tui/tool_panel/density.py      # DensityTier, DensityInputs, DensityResolver
hermes_cli/tui/tool_panel/_footer.py      # FooterPane (set_density, _refresh_visibility, _last_summary, on_resize, _remediation_row)
hermes_cli/tui/tool_panel/_core.py        # ToolPanel (_resolver, _on_tier_change, watch_collapsed; subscribes _on_tier_change at __init__)
hermes_cli/tui/tool_panel/_completion.py  # set_result_summary (writes fp.styles.display), _apply_complete_auto_collapse (constructs DensityInputs, calls resolve)
hermes_cli/tui/tool_panel/_actions.py     # action_toggle_collapse, action_density_trace (each constructs DensityInputs, calls resolve)
hermes_cli/tui/tool_blocks/_header.py     # _DROP_ORDER (single list), trim_tail_for_tier, _trim_tail_segments (with hero preempt block)
```

**Three call sites construct `DensityInputs` and call `resolve()` today** — none is wrapped in a helper. They are: `_completion.py::_apply_complete_auto_collapse` (auto path), `_actions.py::action_toggle_collapse` (T/c-key cycle), `_actions.py::action_density_trace` (TRACE entry). DF-4 unifies them via a new `_build_density_inputs` helper.

**Four paths write `FooterPane.styles.display` today:** (1) `_refresh_visibility` (DR-3, density-driven; reached via `_on_tier_change → set_density → _refresh_visibility`); (2) `watch_collapsed` (collapsed-reactive, lines 229–230 of `_core.py`); (3) `set_result_summary` mid-method direct write (lines 440–442 of `_completion.py`); (4) `set_result_summary` trailing `_refresh_visibility()` call (lines 495–496 of `_completion.py`). DF-4 collapses all four into a single `set_budget`-driven path (steps 3–6 below address each in turn).

Public resolver API today:

```python
class DensityResolver:
    @property
    def tier(self) -> DensityTier: ...
    def subscribe(self, fn: Callable[[DensityTier], None]) -> None: ...
    def resolve(self, inputs: DensityInputs) -> DensityTier: ...   # fires listeners on change
```

`DensityInputs` fields today: `phase`, `is_error`, `has_focus`, `user_scrolled_up`, `user_override`, `user_override_tier`, `body_line_count`, `threshold`, `row_budget`, `kind`.

`FooterPane` state today: `_last_summary: ResultSummaryV4 | None`, `_density: DensityTier`, `_show_all_artifacts: bool`, `_last_resize_w: int`. CSS classes already gate subrow visibility: `has-stderr`, `has-remediation`, `has-artifacts`, `has-actions`, `compact`.

---

## DF-1 — Add `LayoutDecision` + `resolve_full()`; extend `DensityInputs`

### Problem

`resolve()` returns only a `DensityTier`, so callers cannot get back the footer-budget decision atomically. Adding a second method that returns a richer decision keeps the existing tier-only callers untouched.

### Fix

**1. Extend `DensityInputs` in `tool_panel/density.py`.** Two new optional fields with defaults preserve every existing call site:

```python
@dataclass(frozen=True)
class DensityInputs:
    phase: "ToolCallState"
    is_error: bool
    has_focus: bool
    user_scrolled_up: bool
    user_override: bool
    user_override_tier: "DensityTier | None"
    body_line_count: int
    threshold: int
    row_budget: "int | None"
    kind: "ResultKind | None" = None
    # new (DF-1):
    has_footer_content: bool = False   # mirrors FooterPane._has_footer_content()
    user_collapsed: bool = False       # True iff user_collapse_override and user_override_tier == COMPACT
```

`user_collapsed` is *derived* state. The single canonical derivation, used in DF-4's `_build_density_inputs`, is:

```python
user_collapsed = bool(
    self._user_collapse_override and self._user_override_tier == DensityTier.COMPACT
)
```

Both `_user_collapse_override` (existing reactive on ToolPanel) and `_user_override_tier` (existing field, line 148 of `_core.py`) are required. The resolver itself does not validate consistency between this field and the standalone `user_override` / `user_override_tier` inputs — they are independent inputs even though derived from the same panel state.

**2. Add `LayoutDecision` in `tool_panel/density.py`** (immediately below `DensityInputs`):

```python
@dataclass(frozen=True)
class LayoutDecision:
    tier: DensityTier
    footer_budget: int   # rows the footer may render (0 → hidden)
    # No `reason` field — the resolver's listener-fire path is the single
    # source of "why" via existing tier transitions. Reason is not needed
    # for the budget decision.
```

**3. Add `resolve_full()` to `DensityResolver`.** It calls the existing `resolve()` (preserving listener semantics) then computes the budget:

```python
def resolve_full(self, inputs: DensityInputs) -> LayoutDecision:
    tier = self.resolve(inputs)            # fires listeners on tier change (unchanged)
    budget = _footer_budget_for(tier, inputs)
    return LayoutDecision(tier=tier, footer_budget=budget)


def _footer_budget_for(tier: DensityTier, inp: DensityInputs) -> int:
    """Map (tier, footer-content presence, user collapse, error) → row budget.

    Budget semantics (consumed by FooterPane._apply_row_budget):
      0  → footer hidden
      1  → chips row only
      2  → chips + stderr_tail (compact, ≤1 line)
      3  → chips + stderr_tail (full, ≤8 lines)
      4  → + remediation row
      5  → + artifact row
      6+ → + action row (TRACE uses 99 as a sentinel for unbounded)
    """
    if inp.user_collapsed or not inp.has_footer_content:
        return 0
    if tier == DensityTier.HERO:
        return 0                                    # body owns the slot
    if tier == DensityTier.COMPACT:
        return 1                                    # chips only
    if tier == DensityTier.TRACE:
        return 99                                   # unbounded
    # DEFAULT
    return 3 if inp.is_error else 2
```

`_footer_budget_for` is module-private (leading underscore) and pure. No `parent_clamp` reason or other new vocabulary is introduced.

### Behavior table

| tier    | user_collapsed | has_footer_content | is_error | budget | rendered                                      |
|---------|----------------|--------------------|----------|--------|-----------------------------------------------|
| HERO    | False          | True               | False    | 0      | hidden — body fills the slot. (HERO + error is unreachable: `_compute` returns DEFAULT when `is_error=True` before HERO can be selected.) |
| DEFAULT | False          | True               | False    | 2      | chips + stderr_tail (compact 1-line)           |
| DEFAULT | False          | True               | True     | 3      | chips + stderr_tail (full ≤8 lines, capped by `.footer-stderr { max-height }` CSS — not by budget logic) |
| COMPACT | False          | True               | any      | 1      | chips row only — no stderr, no remediation     |
| TRACE   | False          | True               | any      | 99     | unbounded — all rows                           |
| any     | True           | any                | any      | 0      | hidden (universal short-circuit)               |
| any     | any            | False              | any      | 0      | hidden (universal short-circuit)               |

The 8-line stderr cap is enforced by existing CSS (`FooterPane > .footer-stderr { max-height: 4 }` — note current value is 4, raised to 8 here is out of scope; `_render_stderr` already slices `lines[-8:]`). No budget arithmetic enforces the cap.

### Tests (DF-1, 9 methods)

```python
class TestLayoutDecisionAndResolveFull:
    def test_layout_decision_fields_are_tier_and_footer_budget()
    def test_resolve_full_returns_layout_decision_instance()
    def test_resolve_full_budget_hero_is_zero()
    def test_resolve_full_budget_default_no_error_is_two()
    def test_resolve_full_budget_default_error_is_three()
    def test_resolve_full_budget_compact_is_one()
    def test_resolve_full_budget_trace_is_unbounded()
    @pytest.mark.parametrize("tier", [HERO, DEFAULT, COMPACT, TRACE])
    def test_resolve_full_user_collapsed_forces_budget_zero(tier)
    def test_resolve_full_fires_listeners_on_tier_change()
```

9 method definitions. pytest reports 12 cases at runtime (the parametrized one runs 4 times); spec-accounting uses the method count.

---

## DF-2 — `FooterPane.set_budget`; budget-driven subrow visibility

### Problem

`FooterPane._refresh_visibility` toggles the entire pane on tier. Subrows (chips, stderr, remediation, artifacts, actions) are gated by independent CSS classes managed by `_render_footer`. There is no mode in which "chips visible, stderr hidden because we're tight on rows but DEFAULT" — that mode is what `set_budget(1)` introduces.

`_show_all_artifacts` is also tied only to TRACE tier inside `_refresh_visibility`. Under the budget model, artifact-row visibility becomes a function of budget≥5; the TRACE-specific `_show_all_artifacts` flip stays where it is (for the artifact-collapse glyph), since TRACE always implies `budget=99` ≥ 5.

### Fix

In `tool_panel/_footer.py`:

**1. Add `set_budget`** (the new primary entry point) and convert `set_density` to a deprecation shim that warns once:

```python
def set_budget(self, budget: int) -> None:
    """Set the maximum subrow count this footer may render."""
    self._budget = int(budget)
    self._refresh_visibility()

def set_density(self, tier: "object") -> None:
    """Deprecated: callers should use set_budget(). Translates tier → budget
    using a lossy table (DEFAULT always → 2 regardless of is_error). Kept
    for tests that pre-date DF-1; production code paths route through
    ToolPanel._apply_decision (DF-4) which calls set_budget directly."""
    from hermes_cli.tui.tool_panel.density import DensityTier
    self._density = tier  # type: ignore[assignment]
    fallback = {
        DensityTier.HERO:    0,
        DensityTier.DEFAULT: 2,
        DensityTier.COMPACT: 1,
        DensityTier.TRACE:   99,
    }.get(tier, 2)
    self.set_budget(fallback)
```

The shim's lossiness (DEFAULT-error gets 2 instead of 3) is documented and accepted — production never goes through it once DF-4 lands.

**2. Replace `_refresh_visibility`.** It now reads `_budget` (default 2 for any pre-DF-4 caller) and applies a row-by-row gate:

```python
# Documentation only — actual ordering is encoded in the `_apply_row_budget`
# code below. Listed here so the priority is greppable; *do not* drive
# rendering from this list (the conditional logic for compact-vs-full
# stderr cannot be expressed as a flat list without more machinery).
_FOOTER_ROW_PRIORITY: tuple[str, ...] = (
    "chips",          # 1 row — exit chip, badges, retry hint
    "stderr_compact", # 1 row — single-line stderr_tail (DEFAULT non-error)
    "stderr_full",    # ≤8 rows — multi-line stderr_tail (DEFAULT error / TRACE)
    "remediation",    # 1 row
    "artifacts",      # 1 row
    "actions",        # 1 row
)


def _refresh_visibility(self) -> None:
    budget = getattr(self, "_budget", 2)
    if budget <= 0 or not self._has_footer_content():
        self.styles.display = "none"
        return
    self.styles.display = "block"
    self._apply_row_budget(budget)


def _apply_row_budget(self, budget: int) -> None:
    rs = self._last_summary
    if rs is None:
        # Pane is shown but no summary yet — nothing more to gate.
        return
    used = 0

    # Row 1: chips (always 1 row when content present)
    has_chips = bool(rs.chips or (rs.exit_code not in (None, 0)))
    if has_chips and used < budget:
        self._content.styles.display = "block"
        used += 1
    else:
        self._content.styles.display = "none"

    # Row 2: stderr — compact (1 row) at budget≥used+1; full (2 rows accounted) at budget≥used+2
    if rs.stderr_tail and used < budget:
        full = (budget - used) >= 2
        self.set_class(not full, "compact")
        self.add_class("has-stderr")
        used += 2 if full else 1
    else:
        self.remove_class("has-stderr")

    # Row 3: remediation
    # Source of remediation text: rs.chips[*].remediation (Chip has .remediation;
    # Action does NOT). Today, _completion.py:425–433 also writes a per-error
    # remediation payload directly into self._remediation_row when the result
    # has an error_kind; that path stays as is. The gate below mirrors both
    # signal sources so an inline-only remediation (no error_kind) still gates
    # the row reservation correctly.
    has_remediation = (
        any(getattr(c, "remediation", None) for c in rs.chips)
        or bool(getattr(rs, "is_error", False) and getattr(rs, "error_kind", None))
    )
    if has_remediation and used < budget:
        self.add_class("has-remediation")
        used += 1
    else:
        self.remove_class("has-remediation")

    # Row 4: artifacts
    if rs.artifacts and used < budget:
        self.add_class("has-artifacts")
        used += 1
    else:
        self.remove_class("has-artifacts")

    # Row 5: actions
    if rs.actions and used < budget:
        self.add_class("has-actions")
    else:
        self.remove_class("has-actions")
```

The actions branch is now guarded by `rs.actions`, matching the pattern of every other row. (Pre-spec the row had no guard at all.)

The `compact` CSS class is now set/cleared exclusively by this method. `on_resize` no longer toggles it (see DF-5).

### Behavior table

Computed by walking `_apply_row_budget` for `rs` containing chips, stderr_tail, one remediation-bearing action, two artifacts, and three actions:

| budget | chips | stderr           | remediation | artifacts | actions |
|--------|-------|------------------|-------------|-----------|---------|
| 0      | —     | —                | —           | —         | —       |
| 1      | ✓ (used=1) | — | — | — | — |
| 2      | ✓ (used=1) | compact (used→2) | — | — | — |
| 3      | ✓ (used=1) | full (used→3)   | — | — | — |
| 4      | ✓ (used=1) | full (used→3)   | ✓ (used→4) | — | — |
| 5      | ✓ (used=1) | full (used→3)   | ✓ (used→4) | ✓ (used→5) | — |
| 6      | ✓ | full | ✓ | ✓ | ✓ |
| 99     | ✓ | full | ✓ | ✓ | ✓ |

### Tests (DF-2, 9)

```python
class TestFooterPaneSetBudget:
    def test_set_budget_zero_hides_footer()
    def test_set_budget_one_shows_chips_only()
    def test_set_budget_two_compact_stderr()           # compact class set
    def test_set_budget_three_full_stderr()            # compact class cleared
    def test_set_budget_four_shows_remediation()  # build rs with a chip carrying .remediation; assert has-remediation class set
    def test_set_budget_five_shows_artifacts()
    def test_set_budget_six_shows_actions()
    def test_set_budget_handles_missing_summary()      # _last_summary is None, no crash
    def test_set_budget_clears_classes_when_content_missing()  # rs.stderr_tail=None → has-stderr removed
```

These all mount a `FooterPane` directly under a minimal `App` (no `HermesApp` — see `feedback_hermesapp_css_varspec_crash`).

---

## DF-3 — Split `_DROP_ORDER` into DEFAULT and COMPACT variants

### Problem

`tool_blocks/_header.py:57` defines a single `_DROP_ORDER`:

```python
_DROP_ORDER = [
    "flash", "remediation", "stderrwarn", "chip", "linecount",
    "duration", "diff", "hero", "chevron", "exit",
]
```

(Drop semantics: items earlier in the list are removed first under width pressure; items later are kept longest. Hero is at index 7 — under heavy pressure it survives most segments.)

For DEFAULT this ordering is right: under deep pressure the user keeps `chevron` (collapse hint) and `exit` (status) plus `hero` (summary). For COMPACT, however, the *footer disappears* (Y-1 today, fixed by DF-2 going forward to budget=1 chips row). At budget=1 the footer carries the exit chip but no summary chip — `hero` in the header tail is the only place the user sees what the tool did. We need COMPACT to weight `hero` higher than `chevron` (collapse hint is redundant when the body is already collapsed) and higher than `duration`/`stderrwarn` (recovery affordances are still surfaced via the budget=1 chips row).

### Fix

In `tool_blocks/_header.py`, rename the existing constant and add the COMPACT variant:

```python
_DROP_ORDER_DEFAULT: list[str] = [
    "flash", "remediation", "stderrwarn", "chip", "linecount",
    "duration", "diff", "hero", "chevron", "exit",
]

_DROP_ORDER_COMPACT: list[str] = [
    # Rationale: in COMPACT the panel body is hidden, so any segment whose
    # information is recoverable from the footer chips row (budget=1) drops
    # first. `flash` is positioned at index 2 (one slot later than DEFAULT's
    # index 0) — in COMPACT, flash carries the "you just toggled" cue that
    # has no body redraw to back it up, so it survives one more drop level
    # before being sacrificed to chip/linecount.
    "chip",          # browse-badge — purely contextual
    "linecount",     # derivable from body line count chip in footer
    "flash",         # ephemeral, but kept above diff/duration in COMPACT
    "diff",          # +N -N — derivable from body
    "duration",      # already shown via age microcopy
    "chevron",       # collapse hint redundant in COMPACT (panel is collapsed)
    "stderrwarn",    # surfaced via footer chips at budget=1
    "remediation",   # ditto
    "hero",          # primary summary — preserve
    "exit",          # always keep
]

# Legacy alias retained for one release; remove in DF-6 sweep.
_DROP_ORDER = _DROP_ORDER_DEFAULT
```

Update `trim_tail_for_tier`:

```python
def trim_tail_for_tier(
    tail_segments: "list[tuple[str, Text]]",
    tail_budget: int,
    tier: "object",
) -> "list[tuple[str, Text]]":
    from hermes_cli.tui.tool_panel.density import DensityTier
    if tier == DensityTier.TRACE:
        return list(tail_segments)
    drop_order = _DROP_ORDER_COMPACT if tier == DensityTier.COMPACT else _DROP_ORDER_DEFAULT
    return _trim_tail_segments(tail_segments, tail_budget, drop_order)
```

`_trim_tail_segments` currently iterates the module-level `_DROP_ORDER` *and* contains a hero-preempt block at the top (lines 100–107) that drops `hero` whenever the only remaining segment names are a subset of `{hero, flash}` and the budget is exceeded. That preempt was added before COMPACT had its own ordering; with `_DROP_ORDER_COMPACT` now placing `hero` second-from-last, the preempt would defeat the new ordering by dropping `hero` whenever the loop has already removed everything down to `hero + flash`. Suppress the preempt for COMPACT:

```python
def _trim_tail_segments(
    segments: "list[tuple[str, Text]]",
    budget: int,
    drop_order: "list[str] | None" = None,
) -> "list[tuple[str, Text]]":
    order = drop_order if drop_order is not None else _DROP_ORDER_DEFAULT
    result = list(segments)
    total_w = sum(s.cell_len for _, s in result)
    names = {name for name, _ in result}

    # Hero-preempt block: drop hero when only {hero, flash} remain and we
    # still exceed budget. Suppressed under COMPACT, where the explicit
    # _DROP_ORDER_COMPACT already prioritises hero over chevron/duration/etc.
    is_compact_order = drop_order is _DROP_ORDER_COMPACT
    if (
        not is_compact_order
        and total_w > budget
        and names <= {"hero", "flash"}
        and "hero" in names
    ):
        for i in reversed(range(len(result))):
            if result[i][0] == "hero":
                total_w -= result[i][1].cell_len
                result.pop(i)
                break

    for name in order:
        if total_w <= budget:
            break
        for i in reversed(range(len(result))):
            if result[i][0] == name:
                total_w -= result[i][1].cell_len
                result.pop(i)
                break
    return result
```

Identity comparison (`drop_order is _DROP_ORDER_COMPACT`) is intentional — callers pass the module-level constant, not a copy. The default-None branch preserves the current contract for any direct external callers (today only `trim_tail_for_tier`).

### Behavior table

Walking COMPACT for a 10-segment tail under pressure (each "drop N" removes the first N items from the list, leaving the suffix):

| pressure | drop count | items kept (COMPACT, suffix of new order) |
|----------|------------|-------------------------------------------|
| none     | 0          | all 10                                    |
| medium   | 3          | diff, duration, chevron, stderrwarn, remediation, hero, exit (7 kept) |
| narrower | 5          | chevron, stderrwarn, remediation, hero, exit (5 kept) |
| tight    | 7          | remediation, hero, exit (3 kept) |
| min      | 8          | hero, exit (2 kept) |

Compared with current single `_DROP_ORDER` at "drop 8": kept = chevron, exit (2 kept) — `hero` would have been gone.

### Tests (DF-3, 6)

```python
class TestDropOrderCompact:
    def test_drop_order_compact_keeps_hero_under_pressure()         # drop 5 → hero in result
    def test_drop_order_compact_drops_diff_before_hero()
    def test_drop_order_compact_keeps_exit_last()                    # parametrize over drop counts
    def test_drop_order_compact_minimum_two_kept_are_hero_and_exit()
    def test_trim_tail_for_tier_default_uses_default_order()         # contract unchanged for DEFAULT
    def test_hero_preempt_suppressed_under_compact_order()           # only {hero, flash} + COMPACT → hero kept
```

---

## DF-4 — Wire `LayoutDecision` through `ToolPanel`; remove all stale display writers

### Problem

Today `DensityInputs` is constructed at three sites (verified above), each followed by a bare `self._resolver.resolve(inputs)` that returns just the tier. Listener fan-out via `_on_tier_change` then writes to the footer through `set_density`. Three additional places mutate `FooterPane.styles.display` directly:

1. `_on_tier_change` (`_core.py:264`) — `self._footer_pane.set_density(tier)` (proxy via DR-3 set_density).
2. `watch_collapsed` (`_core.py:229–230`) — `fp.styles.display = "block" if want_fp else "none"`.
3. `set_result_summary` (`_completion.py:440–442`) — `self._footer_pane.styles.display = "block" if show else "none"`.

Layering all three on top of a budget-driven footer would race: `_apply_decision → set_budget → display="block"` competes with `watch_collapsed` setting `"none"`, and `set_result_summary` clobbers both at completion. The spec must make `set_budget` the *only* writer to `FooterPane.styles.display`.

### Fix

**Step 1 — Add `_build_density_inputs` and `_last_decision` on `ToolPanel`.** Hoist the duplicated `DensityInputs` construction out of `_completion.py:338` and `_actions.py:51, 82` into one method on `ToolPanel`. The current `_apply_complete_auto_collapse` does an early-return when `has_focus` is true (line 329: `if has_focus: self._should_auto_collapse = True; return`), then constructs `DensityInputs(has_focus=False, ...)`. The two action paths construct `DensityInputs` without consulting focus at all. To preserve all three behaviors, the helper accepts a `has_focus` keyword and the call sites supply it explicitly:

```python
# tool_panel/_core.py — new method on ToolPanel

def _build_density_inputs(
    self,
    *,
    has_focus: bool,
    user_override: bool | None = None,
    user_override_tier: "DensityTier | None" = None,
) -> "DensityInputs":
    from hermes_cli.tui.tool_panel.density import DensityInputs, DensityTier
    fp = self._footer_pane
    has_footer_content = bool(fp is not None and fp._has_footer_content())
    user_collapsed = bool(
        self._user_collapse_override and self._user_override_tier == DensityTier.COMPACT
    )
    # Preserve existing per-call-site values for fields where today's three
    # inline constructions diverge:
    #   _completion.py: phase from view-state, kind from view-state, threshold
    #     computed inline from category default + diff override, user_scrolled_up
    #     from output-panel scroll state.
    #   _actions.py:    phase from view-state, kind from view-state, threshold
    #     from category default, user_scrolled_up=False (action paths do not check).
    # The helper inlines the union of those reads; each call site passes the
    # values it can compute and accepts the helper's defaults otherwise.
    return DensityInputs(
        phase=self._current_phase(),
        is_error=self._is_error_now(),
        has_focus=has_focus,
        user_scrolled_up=self._output_user_scrolled_up(),
        user_override=(self._user_collapse_override if user_override is None else user_override),
        user_override_tier=(self._user_override_tier if user_override_tier is None else user_override_tier),
        body_line_count=self._body_line_count(),
        threshold=self._collapse_threshold(),
        row_budget=None,
        kind=self._result_kind(),
        has_footer_content=has_footer_content,
        user_collapsed=user_collapsed,
    )

def _apply_decision(self, decision: "LayoutDecision") -> None:
    self._last_decision = decision
    fp = self._footer_pane
    if fp is not None:
        fp.set_budget(decision.footer_budget)
```

`_current_phase`, `_is_error_now`, `_output_user_scrolled_up`, `_body_line_count`, `_collapse_threshold`, `_result_kind` are private helpers extracted from the corresponding inline expressions in `_completion.py:303–337` and `_actions.py:40–64`. Each helper does *exactly* what the inline form does — no new behavior. The extraction is a pure refactor; correctness is asserted by existing density-resolver tests passing unchanged after step 1 lands.

**`_collapse_threshold()` contract.** Returns `_CATEGORY_DEFAULTS[self._category].default_collapsed_lines`, with the diff override applied (`if spec.primary_result == "diff": return 20`). This matches `_completion.py:312–319` exactly. Action paths receive this same value, which is a behavior change from today (action paths today pass the un-overridden category default). The change is **safe**: when a path sets `user_override=True`, the resolver returns `user_override_tier` at `density.py:104–105` (the user-override branch) before threshold is read, so the threshold value is never consulted on action-driven resolves. The unified threshold helper is therefore correct for all three call sites.

`_last_decision: LayoutDecision | None = None` is initialised in `ToolPanel.__init__` next to `self._resolver = DensityResolver()`.

The early-return guard in `_apply_complete_auto_collapse` (`if has_focus: self._should_auto_collapse = True; return`) **stays put** — the helper is invoked only after the guard, and the call site passes `has_focus=False` to mirror today's exact contract:

```python
# _completion.py::_apply_complete_auto_collapse — after the existing focus guard
if has_focus:
    self._should_auto_collapse = True
    return
inputs = self._build_density_inputs(has_focus=False)
```

Action call sites pass the live focus state:

```python
# _actions.py — both action_toggle_collapse and action_density_trace
inputs = self._build_density_inputs(
    has_focus=self.has_focus,
    user_override=True,
    user_override_tier=requested_tier,           # or DensityTier.TRACE for action_density_trace
)
```

**Step 2 — Switch all three resolve call sites to `resolve_full` + `_apply_decision`.** Using the helper-call shapes shown in step 1 above:

```python
# _completion.py::_apply_complete_auto_collapse  (current resolve at line 351)
inputs = self._build_density_inputs(has_focus=False)   # focus-guarded above
decision = self._resolver.resolve_full(inputs)
self._apply_decision(decision)

# _actions.py::action_toggle_collapse  (current resolve at line 66)
inputs = self._build_density_inputs(
    has_focus=self.has_focus,
    user_override=True,
    user_override_tier=requested_tier,
)
decision = self._resolver.resolve_full(inputs)
self._apply_decision(decision)

# _actions.py::action_density_trace  (current resolve at line 97)
inputs = self._build_density_inputs(
    has_focus=self.has_focus,
    user_override=True,
    user_override_tier=DensityTier.TRACE,
)
decision = self._resolver.resolve_full(inputs)
self._apply_decision(decision)
```

**Step 3 — Remove the `set_density` call from `_on_tier_change`.** The listener no longer touches the footer; budget delivery flows through `_apply_decision`:

```python
# _core.py:258 onward — _on_tier_change after DF-4
def _on_tier_change(self, tier: DensityTier) -> None:
    self.density = tier
    self.collapsed = (tier == DensityTier.COMPACT)
    self._auto_collapsed = (tier == DensityTier.COMPACT) and not self._user_collapse_override
    # No footer write here. _apply_decision is the only path.
    header = getattr(self._block, "_header", None)
    if header is not None:
        header._density_tier = tier
        header.refresh()
    vs = self._view_state or self._lookup_view_state()
    if vs is not None:
        from hermes_cli.tui.services.tools import set_axis
        set_axis(vs, "density", tier)
```

Note: `self.collapsed = (tier == DensityTier.COMPACT)` still fires `watch_collapsed`, so step 4 below is required to prevent that callback from clobbering the footer.

**Atomicity requirement: steps 3 and 4 must land in a single commit.** Between step 3 (which removes the footer write from `_on_tier_change`) and step 4 (which removes the footer write from `watch_collapsed`), there is an intermediate state where the *only* writer to the footer for COMPACT transitions is `watch_collapsed`'s `want_fp = (not new) and ...` clause — which forces `display="none"` on collapse and re-evaluates `_has_footer_content()` on expand, ignoring `_budget` entirely. Landing them in separate commits would yield a broken intermediate where COMPACT tier silently shows the wrong footer state.

**Step 4 — Remove the footer-display branch from `watch_collapsed`.** Lines 218–229 of `_core.py` (the entire `fp` block from `fp = self._footer_pane` down to `fp.styles.display = "block" if want_fp else "none"`) shrink to:

```python
# _core.py::watch_collapsed — replacement for the fp block (lines 218–229)
fp = self._footer_pane
if fp is not None and new and fp._show_all_artifacts:
    # Collapsing the panel should still reset the artifact-expand flag,
    # so the next expansion starts in the default summary state.
    fp._show_all_artifacts = False
    fp._rebuild_chips()
# Footer visibility is owned by _apply_decision → set_budget. Do not write
# fp.styles.display from this watcher; doing so races with the budget path.
```

**Step 5 — Replace the trailing display write in `set_result_summary` with a re-application of the last decision.** Lines 440–442 of `_completion.py`:

```python
# _completion.py::set_result_summary — replacement for lines 440–442
if self._last_decision is not None:
    self._apply_decision(self._last_decision)
else:
    # First completion: set_result_summary runs before _apply_complete_auto_collapse
    # because _apply_complete_auto_collapse fires from _post_complete_tidy via a
    # later call path. _last_decision is therefore guaranteed None on first
    # completion. Fallback budget=2 is the DEFAULT non-error budget; it gives the
    # chips row + 1-line stderr, which is the most defensive minimum until the
    # auto-collapse path produces the real decision.
    self._footer_pane.set_budget(2 if self._footer_pane._has_footer_content() else 0)
```

**Step 6 — Remove the trailing `_refresh_visibility()` from `set_result_summary` (line 495–496 of `_completion.py`).** This call was the legacy "force re-evaluate" path that DR-3 added when the footer was display-binary. After step 5 it is redundant: `_apply_decision → set_budget → _refresh_visibility` already runs with the correct `_budget`. Calling `_refresh_visibility` again with `_budget` already set is idempotent but masks bugs by hiding state-out-of-sync issues. Delete the two-line block:

```python
# _completion.py — DELETE these two lines (currently 495–496):
if self._footer_pane is not None:
    self._footer_pane._refresh_visibility()
```

After Steps 1–6, `set_budget` is the only writer to `FooterPane.styles.display` reachable from the panel's main code paths. `set_density` is still in the file but is reachable only by tests that pre-date this spec (DF-2 §Fix shim).

### Tests (DF-4, 6)

```python
class TestApplyDecision:
    def test_apply_decision_stores_last_decision_and_calls_set_budget()
    def test_apply_decision_with_no_footer_pane_does_not_raise()
    def test_resolve_full_listener_fires_once_on_tier_change()
    def test_build_density_inputs_populates_has_footer_content_and_user_collapsed()
    def test_watch_collapsed_does_not_write_footer_display()         # spy on fp.styles.display setter
    def test_set_result_summary_reapplies_last_decision()             # set_budget called with last decision's budget
```

The previously proposed `test_apply_decision_skips_listeners_when_tier_unchanged` is dropped — already covered by `DensityResolver.resolve()`'s own test suite.

---

## DF-5 — Drop width-driven `compact` class toggle

### Problem

`FooterPane.on_resize` (current `_footer.py`) toggles the `compact` class when terminal width crosses `THRESHOLD_NARROW`. After DF-2, the same class is set/cleared by `_apply_row_budget` based on row budget. Two writers to the same class race; whichever fires last wins, and width changes can flip a budget=3 footer into compact rendering for one frame.

### Fix

Trim `on_resize` to:

```python
def on_resize(self, event: object) -> None:
    width = getattr(getattr(event, "size", None), "width", 80)
    self._last_resize_w = width
    # 'compact' class is owned by _apply_row_budget (DF-2). Width tracking
    # is preserved for future width-aware budget clamping (currently unused).
```

The `_last_resize_w` cache is retained because resolver inputs may eventually consume terminal width directly (`row_budget` is already a placeholder field for that). If a future spec doesn't materialize, a follow-up sweep can remove the cache; the spec acknowledges this as a known unused field rather than silent dead code.

### Tests (DF-5, 2)

```python
class TestCompactClassBudgetDriven:
    def test_compact_class_set_at_budget_two_regardless_of_width()
    def test_compact_class_cleared_at_budget_three_regardless_of_width()
```

Both tests resize the pane to a wide width *and* a narrow width to confirm the class state depends only on the most recent `set_budget` call, not on width.

---

## DF-6 — Migration sweep: rename `_DROP_ORDER`, drop legacy aliases

### Problem

After DF-3 the module-level alias `_DROP_ORDER = _DROP_ORDER_DEFAULT` exists for one release. Direct readers (tests, future code) should migrate.

### Fix

Run `grep -rn "_DROP_ORDER\b" hermes_cli tests` and convert each to `_DROP_ORDER_DEFAULT` or `_DROP_ORDER_COMPACT` based on intent. Once the sweep is done, remove the alias.

There is no `LayoutDecision`-vs-`footer_visible` migration to do, because `LayoutDecision` is a brand-new type — no existing call sites read a `footer_visible` field anywhere on the branch (verified via `grep -rn footer_visible hermes_cli tests` returning no hits).

### Tests (DF-6, 4)

```python
class TestDropOrderMigration:
    def test_drop_order_default_alias_equals_legacy_drop_order()    # _DROP_ORDER is _DROP_ORDER_DEFAULT
    def test_drop_order_default_contains_hero_at_index_seven()
    def test_drop_order_compact_contains_hero_at_index_eight()
    def test_drop_order_compact_contains_exit_at_index_nine()
```

Index-based assertions catch reorder regressions; if a future change wants to move `hero`, the test forces an explicit decision.

---

## Implementation order

DF-1 unlocks DF-2 (which reads the budget the resolver computes). DF-3 is independent of DF-1/DF-2 — it touches only `tool_blocks/_header.py`. DF-4 depends on DF-1 and DF-2. DF-5 depends on DF-2. DF-6 is the cleanup sweep.

Recommended order:

1. **DF-1** — extend `DensityInputs`, add `LayoutDecision`, add `resolve_full`. No behavior change at any call site (no one calls `resolve_full` yet).
2. **DF-3** — split drop-order. Standalone; changes COMPACT behavior immediately. Land early because Y-2 is the most user-visible quick win.
3. **DF-2** — `set_budget` + `_apply_row_budget`. Existing `set_density` callers continue to work via the shim.
4. **DF-4** — wire `_apply_decision`. Production switches from `resolve` to `resolve_full`. Footer budget begins flowing from resolver to `set_budget`.
5. **DF-5** — drop width-driven compact toggle. Safe only after DF-2.
6. **DF-6** — rename sweep + drop legacy `_DROP_ORDER` alias.

---

## Test file layout

```python
# tests/tui/test_tool_density_footer_budget.py

class TestLayoutDecisionAndResolveFull:    # DF-1, 9 methods (one parametrized × 4 → 12 cases)
class TestFooterPaneSetBudget:              # DF-2, 9 methods
class TestDropOrderCompact:                 # DF-3, 6 methods
class TestApplyDecision:                    # DF-4, 6 methods
class TestCompactClassBudgetDriven:         # DF-5, 2 methods
class TestDropOrderMigration:               # DF-6, 4 methods
# Total: 36 methods (9+9+6+6+2+4); pytest reports 39 cases at runtime (parametrize × 4 in DF-1).
```

DF-1/DF-3/DF-6 are pure data assertions — no widget mount. DF-2/DF-4/DF-5 mount a `FooterPane` under a minimal `App(App)` (not `HermesApp`) to sidestep the CSS VarSpec crash documented in `feedback_hermesapp_css_varspec_crash`.
