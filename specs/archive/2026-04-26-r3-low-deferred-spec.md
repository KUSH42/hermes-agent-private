# Tool Call System — R3-LOW: Deferred Low-Severity Fixes

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit Round 3 deferred LOWs — §5A (duplicate `collapsed=False`), §2A (`_DROP_ORDER` per-tier policy), §2B (view-state mirror note), §3B (comment-only)
**Source audit:** `2026-04-25-tool-call-system-audit-round3.md`
**Test file:** `tests/tui/test_r3_low_deferred.py`
**Estimated tests:** 9

---

## Summary

Four LOW items explicitly deferred from R3-VOCAB. All are mechanical; none are blocking. The
most impactful is LOW-1 (duplicate collapse writers), which removes a copy-hazard that will
grow as new completion paths are added. LOW-2 (`_DROP_ORDER` per-tier policy) closes the last
gap in the "one density resolver per block" concept frame at the header layer. LOW-3 and LOW-4
are comment/cleanup only.

**Dependency note:** LOW-1 has a soft dependency on **R3-NESTED** (a forthcoming spec that
routes error completions through the density resolver, so the resolver — not a direct write —
owns the `is_error → collapsed=False` transition). Implement R3-NESTED first **or** verify
that nothing between `set_result_summary` and `_post_complete_tidy` can change `collapsed`
back to `True` before removing line 484.

---

## LOW-1 — Remove duplicate `is_error → collapsed=False` writers

### Problem

`tool_panel/_completion.py` has two direct writes of `self.collapsed = False` on error
completion:

- **Line 374** — inside `set_result_summary` (runs first)
- **Line 484** — inside `_post_complete_tidy` (runs after footer update)

`_post_complete_tidy` has an early return for the error path:

```python
def _post_complete_tidy(self, summary):
    ...
    if summary.is_error:
        self.collapsed = False   # line 484 — early return, never reaches resolver
        return
    ...
    self._apply_complete_auto_collapse()   # only called for non-error completions
```

For `is_error=True`, `_apply_complete_auto_collapse` is **never called** — the resolver
does not fire for this path. Line 484 is redundant for a different reason: line 374 already
wrote `collapsed = False` before `set_result_summary` returned, and nothing in the
error-completion path changes `collapsed` between that write and the deferred
`_post_complete_tidy` call. Line 484 is therefore a same-value write.

`DensityResolver._compute` returns `DensityTier.DEFAULT` for `is_error=True`
(`density.py:88`), but this only matters when `resolve()` is called — which only happens
via `_apply_complete_auto_collapse`, which the error path never reaches.

### Fix

**Step 1:** In `_completion.py`, at line 374 (`set_result_summary`), add a comment naming
the invariant. Keep the write — it is the **only** thing uncollapsing the panel for error
completions (the resolver is not called for this path):

```python
# _completion.py, set_result_summary (line ~372-374)
if summary.is_error:
    # Eager uncollapse — resolver (_apply_complete_auto_collapse) is never called for
    # error completions (_post_complete_tidy returns early). This write is the sole owner.
    self.collapsed = False
```

**Step 2:** Remove the duplicate write at line 484 (`_post_complete_tidy`). It is safe
to remove because line 374 already ran and nothing between the two calls changes
`collapsed` for error completions:

```python
# _completion.py, _post_complete_tidy (line ~483-485) — BEFORE:
if summary.is_error:
    self.collapsed = False
    return

# AFTER (remove the collapsed write; keep the early return):
if summary.is_error:
    return
```

**Condition for safe removal:** Confirm no event handler or reactive watcher sets
`collapsed = True` between `set_result_summary` returning and `_post_complete_tidy`
running (i.e., within one refresh cycle). Reading `_core.py` `watch_collapsed` and
`_actions.py` confirms the only writers are the resolver callback and explicit user
toggle — neither fires automatically during the error-completion refresh cycle.

### Tests (2)

- `test_error_summary_only_one_collapse_write` — mock `collapsed` setter, call
  `set_result_summary(error_summary)` → confirm exactly one `collapsed = False` assignment
  happens in the `set_result_summary` call (not in `_post_complete_tidy`)
- `test_post_complete_tidy_does_not_write_collapsed` — mock `collapsed` setter, call
  `_post_complete_tidy(error_summary)` after `set_result_summary` already ran → confirm no
  additional `collapsed = False` write in `_post_complete_tidy`

---

## LOW-2 — Per-tier drop policy in `_DROP_ORDER`

### Problem

`trim_tail_for_tier` in `tool_blocks/_header.py` already handles `TRACE` (no drop) but uses
the same generic `_DROP_ORDER` list for HERO, DEFAULT, and COMPACT. Concept §"single density
resolver" says "one density resolver per block — header / body / footer subscribe." The header
subscribes (`_on_tier_change` → `header._density_tier = tier`) but ignores tier in its drop
decisions except for TRACE.

Missing per-tier policies:
- **HERO** — block has short, high-signal payload. The "hero" segment specifically should never
  be dropped even at very narrow widths. Current behavior: `hero` is at position 7 in
  `_DROP_ORDER` (0-indexed, of 10 entries), meaning `flash`, `remediation`, `stderrwarn`,
  `chip`, `linecount`, `duration`, and `diff` are dropped first — hero survives those — but
  hero is then dropped before `chevron` and `exit`. In HERO tier, hero must survive even when
  everything else is gone.
- **COMPACT** — block is auto-collapsed; header is the only visible row. Drop order should
  aggressively prefer `exit` and `chip` (browse badge tells user what happened), dropping
  everything else early.

### Fix

**Import prerequisite:** `_header.py` currently imports `DensityTier` only inside
functions to avoid potential circular imports. The tier-keyed dict requires `DensityTier`
at module scope. Before adding the dict, verify the import cycle is safe:
`_header.py → density.py → tool_payload.py` — `tool_payload.py` does not import from
`tool_blocks`, so a module-level import is safe. Add to the top-of-file imports block:

```python
from hermes_cli.tui.tool_panel.density import DensityTier
```

Replace the single `_DROP_ORDER` with tier-keyed lists and a lookup dict. Also update
`trim_tail_for_tier` and `_trim_tail_segments`. All three changes belong to this step.

**3a — new module-level lists and dict:**

```python
# tool_blocks/_header.py  (replaces the old _DROP_ORDER list)

# Tier-specific drop order — earlier entries are dropped first at narrow widths.
_DROP_ORDER_DEFAULT: list[str] = [
    "flash",       # ephemeral — fine to lose
    "remediation", # long hint, tolerable
    "stderrwarn",  # redundant with exit
    "chip",        # browse badge, lowest signal
    "linecount",   # nice-to-have
    "duration",    # age microcopy covers it
    "diff",        # structural
    "hero",        # primary summary
    "chevron",     # collapse hint
    "exit",        # highest signal — keep last
]

_DROP_ORDER_HERO: list[str] = [
    "flash",       # ephemeral
    "remediation", # long hint
    "stderrwarn",  # redundant
    "chip",        # browse badge
    "linecount",   # size context
    "duration",    # timing
    "diff",        # secondary vs hero payload
    "chevron",     # collapse hint (block is expanded)
    # "hero" omitted — protected via protect_hero=True; must never be dropped in HERO tier
    "exit",        # keeps last (hero blocks rarely have exit)
]

_DROP_ORDER_COMPACT: list[str] = [
    "flash",       # ephemeral
    "remediation", # long hint — primary collapsed signal is exit
    "linecount",   # size context irrelevant when collapsed
    "diff",        # structural — collapsed blocks hide body anyway
    "hero",        # body hidden — hero chip not useful
    "chevron",     # collapse hint still useful but low-priority
    "duration",    # timing
    "stderrwarn",  # still useful alongside exit
    "chip",        # browse badge — keep: tells user what happened
    "exit",        # keep last — most informative when collapsed
]

_DROP_ORDER_BY_TIER: dict[DensityTier, list[str]] = {
    DensityTier.HERO:    _DROP_ORDER_HERO,
    DensityTier.DEFAULT: _DROP_ORDER_DEFAULT,
    DensityTier.COMPACT: _DROP_ORDER_COMPACT,
    DensityTier.TRACE:   [],  # never drop under TRACE (handled in trim_tail_for_tier)
}
```

**3b — updated `_trim_tail_segments`** (add `drop_order` and `protect_hero` params). The
existing function has a special pre-loop case that drops "hero" when only hero+flash remain
and the total still exceeds budget. This fires before `drop_order` and would silently drop
"hero" in HERO tier at extreme widths — contradicting the HERO goal. Gate it on `protect_hero`:

```python
def _trim_tail_segments(
    segments: "list[tuple[str, Text]]",
    budget: int,
    drop_order: "list[str] | None" = None,
    protect_hero: bool = False,
) -> "list[tuple[str, Text]]":
    if drop_order is None:
        drop_order = _DROP_ORDER_DEFAULT
    result = list(segments)
    total_w = sum(s.cell_len for _, s in result)
    names = {name for name, _ in result}
    # Special case: when only hero+flash remain and still over budget, drop hero as last
    # resort — EXCEPT in HERO tier where hero must never be dropped.
    if (not protect_hero
            and total_w > budget
            and names <= {"hero", "flash"}
            and "hero" in names):
        for i in reversed(range(len(result))):
            if result[i][0] == "hero":
                total_w -= result[i][1].cell_len
                result.pop(i)
                break
    for name in drop_order:
        if total_w <= budget:
            break
        for i in reversed(range(len(result))):
            if result[i][0] == name:
                total_w -= result[i][1].cell_len
                result.pop(i)
                break
    return result
```

**3c — updated `trim_tail_for_tier`** (remove stale local `DensityTier` import now covered
by the module-level import added in the import prerequisite; pass `protect_hero` for HERO
tier):

```python
def trim_tail_for_tier(
    tail_segments: "list[tuple[str, Text]]",
    tail_budget: int,
    tier: "object",
) -> "list[tuple[str, Text]]":
    if tier == DensityTier.TRACE:
        return list(tail_segments)
    order = _DROP_ORDER_BY_TIER.get(tier, _DROP_ORDER_DEFAULT)  # type: ignore[arg-type]
    protect = (tier == DensityTier.HERO)
    return _trim_tail_segments(tail_segments, tail_budget, drop_order=order, protect_hero=protect)
```

Remove the old `_DROP_ORDER` module-level list.

### Tests (7)

- `test_hero_tier_never_drops_hero_segment` — HERO tier, budget=1 (extreme) → "hero" segment
  still present even when all other segments are dropped; verifies `protect_hero=True` blocks
  the pre-loop special case
- `test_hero_tier_drops_remediation_before_diff` — HERO tier, moderate budget → "remediation"
  dropped before "diff"; "hero" remains
- `test_compact_tier_keeps_chip_and_exit` — COMPACT tier, very narrow budget → only "exit" and
  "chip" remain
- `test_compact_tier_drops_remediation_early` — COMPACT tier → "remediation" dropped before
  "exit", "chip", "stderrwarn"
- `test_default_tier_uses_default_order` — DEFAULT tier behavior unchanged from original
  `_DROP_ORDER`; "hero" dropped after "diff"
- `test_default_tier_drops_hero_at_extreme_width` — DEFAULT tier, budget=1 → pre-loop special
  case fires; "hero" is dropped (protect_hero=False for DEFAULT)
- `test_trace_tier_drops_nothing` — TRACE tier, arbitrarily narrow budget → all segments
  preserved

---

## LOW-3 — `BodyPane.__init__` renderer init comment

### Problem

`tool_panel/_footer.py:148` calls `pick_renderer` with `phase=ToolCallState.STREAMING`.
The `STREAMING` phase is correct — the stream loop re-picks the renderer on first
`append_tool_output` — but the bare kwarg reads as suspicious to future readers unfamiliar
with the lifecycle.

### Fix

Add a one-line comment above the `pick_renderer` call (comment only — no code change):

```python
# _footer.py, BodyPane.__init__ (~line 148)
# Initial phase is STREAMING; pick_renderer is re-invoked on first append_tool_output.
renderer_cls = pick_renderer(
    _STREAMING_EMPTY_CLS, _payload,
    phase=ToolCallState.STREAMING,
    density=DensityTier.DEFAULT,
)
self._renderer = renderer_cls(_payload, _STREAMING_EMPTY_CLS)
```

No tests — comment only.

---

## LOW-4 — View-state mirror note in `_on_tier_change`

### Problem

`_core.py:260` writes `self.density` (widget reactive) and line 274 writes `set_axis(vs, "density", tier)`. These are two separate writes to two consumers; the sub-tick gap between them is the "non-atomic" concern from §2B. Current consumers tolerate it; this LOW is about documenting the contract so future readers don't try to consolidate.

### Fix

Add a two-line comment in `_on_tier_change`:

```python
def _on_tier_change(self, tier: DensityTier) -> None:
    """Resolver subscriber — apply tier change to all consumers."""
    # Two separate writes: `self.density` drives CSS/layout; `set_axis(vs, "density", ...)`
    # notifies cross-subsystem watchers. Both must stay; view-state is not the source of
    # truth for `self.density` (resolver is). Sub-tick gap is intentional.
    self.density = tier
    ...
```

No tests — comment only.

---

## Implementation order

1. **LOW-2** first — self-contained, touches only `_header.py`; no deps on other LOWs.
2. **LOW-1** second — safe to implement once you confirm nothing in the error-completion
   refresh cycle writes `collapsed = True` between `set_result_summary` and the deferred
   `_post_complete_tidy`. Preferably after R3-NESTED ships so the resolver fully owns the
   `is_error → collapsed=False` transition and line 374 can also be removed.
3. **LOW-3** and **LOW-4** — any order, any time; both are comment-only, no code change.

---

## Test file layout

```python
# tests/tui/test_r3_low_deferred.py

class TestDuplicateCollapseWriters:    # 2 tests — LOW-1
class TestDropOrderTiers:              # 7 tests — LOW-2
# Total: 9 tests
# LOW-3 and LOW-4 have no tests (comment changes only)
```

All tests use `types.SimpleNamespace` / direct function calls. No full app runs.
