# Tool Call System — R3-NESTED: Parent→Child Density Propagation Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit Round 3 § 4 (Cat. 4A + Cat. 4B) — `2026-04-25-tool-call-system-audit-round3.md`
**Test file:** `tests/tui/test_r3_nested_density.py`
**Estimated tests:** 13

---

## Summary

`ChildPanel` inherits `ToolPanel` (which owns a `DensityResolver`) but drives its own
parallel `_compact_mode: bool` flag instead of routing through the resolver. `SubAgentPanel`
has no density signal; its collapse/expand actions call `child.set_compact()` directly,
bypassing the resolver entirely. The audit design call: **subscription** (Option 2) —
add a `parent_clamp: DensityTier | None` field to `DensityInputs`, surface a `density_tier`
reactive on `SubAgentPanel`, and wire `ChildPanel` to subscribe and re-resolve.

This spec closes the last open frame limit from `docs/concept.md` §"Where this frame does not
fit cleanly": "child density resolver inherits a clamp from parent."

---

## NESTED-1 — Add `parent_clamp` to `DensityInputs`

### Problem

`DensityInputs` (`tool_panel/density.py:43-54`) has no slot for a parent-driven floor. The
resolver is pure logic — it cannot query the DOM — so the parent constraint must be passed in
as a value field.

### Fix

`DensityInputs` is `@dataclass(frozen=True)`. Add one optional field with default `None`:

```python
# tool_panel/density.py — DensityInputs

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
    parent_clamp: "DensityTier | None" = None   # ← NEW: tightest tier a parent allows
```

`_compute` applies the clamp as a one-way floor (can only make tier tighter, never looser).
Wrap the existing body of `_compute` to produce a local `_base` result, then apply the clamp.
The `is_error` modal override must NOT be tightened — an error block always expands.

```python
@staticmethod
def _compute(inp: DensityInputs) -> DensityTier:
    from hermes_cli.tui.services.tools import ToolCallState
    # -- Modal overrides
    if inp.is_error:
        _base = DensityTier.DEFAULT
    elif inp.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
        _base = DensityTier.DEFAULT
    elif inp.has_focus:
        _base = DensityTier.DEFAULT
    # -- User override path
    elif inp.user_override and inp.user_override_tier == DensityTier.HERO:
        if (
            inp.kind not in _HERO_KINDS
            or inp.body_line_count == 0
            or inp.body_line_count > _HERO_MAX_LINES
        ):
            _base = DensityTier.DEFAULT
        else:
            _base = DensityTier.HERO
    elif inp.user_override and inp.user_override_tier is not None:
        _base = inp.user_override_tier
    # -- Scroll protection
    elif inp.user_scrolled_up:
        _base = DensityTier.DEFAULT
    # -- HERO auto-clause
    elif inp.phase in (ToolCallState.COMPLETING, ToolCallState.DONE):
        if (
            inp.body_line_count > 0
            and inp.body_line_count <= _HERO_MAX_LINES
            and inp.kind in _HERO_KINDS
        ):
            _base = DensityTier.HERO
        elif inp.body_line_count > inp.threshold:
            _base = DensityTier.COMPACT
        else:
            _base = DensityTier.DEFAULT
    else:
        _base = DensityTier.DEFAULT

    # Parent clamp: tightest tier wins (higher rank = tighter).
    # is_error exemption: error blocks always expand regardless of parent state.
    if inp.parent_clamp is not None and not inp.is_error and inp.parent_clamp.rank > _base.rank:
        return inp.parent_clamp
    return _base
```

### Behavior table

Tier ranks: HERO=0 (loosest), DEFAULT=1, COMPACT=2, TRACE=3 (tightest). Higher rank wins.

| `_base` | `is_error` | `parent_clamp` | result  |
|---------|------------|----------------|---------|
| HERO (0)    | False | None          | HERO    |
| HERO (0)    | False | COMPACT (2)   | COMPACT |
| DEFAULT (1) | False | COMPACT (2)   | COMPACT |
| COMPACT (2) | False | DEFAULT (1)   | COMPACT |
| DEFAULT (1) | False | None          | DEFAULT |
| HERO (0)    | False | TRACE (3)     | TRACE   |
| DEFAULT (1) | True  | COMPACT (2)   | DEFAULT |

### Tests (4)

- `test_parent_clamp_tightens_default` — resolver with parent_clamp=COMPACT and base=DEFAULT → COMPACT
- `test_parent_clamp_tightens_hero` — resolver with parent_clamp=COMPACT and base=HERO → COMPACT
- `test_parent_clamp_does_not_tighten_error` — resolver with is_error=True, parent_clamp=COMPACT → DEFAULT (error wins)
- `test_parent_clamp_none_passthrough` — resolver with parent_clamp=None, base=HERO → HERO unchanged

---

## NESTED-2 — Add `_parent_clamp_tier` hook to `ToolPanel`

### Problem

`_apply_complete_auto_collapse` (`_completion.py:338-351`) and `_density_cycle`
(`_actions.py:51-66`, `_actions.py:82-97`) build `DensityInputs` in-place. They both need to
pass `parent_clamp`. Rather than coupling these three sites to a ChildPanel-specific concept,
add a protected hook on `ToolPanel` that defaults to `None` and that `ChildPanel` can shadow.

### Fix

In `tool_panel/_core.py`, add to `__init__`:

```python
self._parent_clamp_tier: "DensityTier | None" = None  # set by ChildPanel via subscription
```

In `_completion.py:338-351` (`_apply_complete_auto_collapse`), add the field to the
`DensityInputs` constructor:

```python
inputs = DensityInputs(
    ...existing fields...,
    parent_clamp=self._parent_clamp_tier,   # ← NEW
)
```

In `_actions.py:51-66` and `_actions.py:82-97` (the two density-cycle action paths), add:

```python
inputs = DensityInputs(
    ...existing fields...,
    parent_clamp=self._parent_clamp_tier,   # ← NEW
)
```

### Tests (0)

No dedicated tests for the field-threading itself. Coverage rationale:

- The `parent_clamp` field semantics are exercised by NESTED-1 unit tests against the resolver
  directly.
- NESTED-4 `test_child_reresolves_when_parent_collapses` and `test_child_error_block_ignores_parent_compact_clamp`
  exercise the full call path through `_apply_complete_auto_collapse`, which builds `DensityInputs`
  with `parent_clamp=self._parent_clamp_tier` — this is the primary integration check.

**Gap acknowledged:** the `_density_cycle` paths in `_actions.py` (lines 51–66, 82–97) are not
directly exercised by any listed test. The implementer must manually verify both sites thread
`parent_clamp` after wiring NESTED-2. A follow-up test `test_density_cycle_respects_parent_clamp`
can be added to `TestChildParentSubscription` if this gap is deemed risk-bearing.

---

## NESTED-3 — `SubAgentPanel.density_tier` reactive + watch_collapsed wiring

### Problem

`SubAgentPanel` has no density signal. `action_compact_all` / `action_expand_all` call
`child.set_compact(bool)` directly. When SubAgentPanel collapses (via `collapsed` reactive),
children are hidden but their resolver is not notified — if they later become visible, they
retain stale tier state.

### Fix

Add a `density_tier` reactive to `SubAgentPanel` and update `watch_collapsed` to drive it:

```python
# sub_agent_panel.py

from hermes_cli.tui.tool_panel.density import DensityTier

class SubAgentPanel(Widget):
    ...
    density_tier: reactive[DensityTier] = reactive(DensityTier.DEFAULT, layout=False)
    ...

    def watch_collapsed(self, v: bool) -> None:
        # Preserve all existing collapse/expand behavior (CSS class, body visibility, etc.),
        # then append the density signal so children can subscribe.
        # --- existing lines (do not remove) ---
        self.set_class(v, "--collapsed")
        if hasattr(self, "_body"):
            self._body.display = not v
        # --- new line ---
        self.density_tier = DensityTier.COMPACT if v else DensityTier.DEFAULT
```

> **Note for implementer:** the existing `watch_collapsed` body may differ from the stub above.
> The only requirement is that `self.density_tier = ...` is assigned at the **end** of the
> method, after all existing layout/display mutations. Do not reorder existing logic.

No change to `action_compact_all` / `action_expand_all` in this spec — those drive
`set_compact()` which is a user-intent action, separate from the automatic propagation. They
are addressed in NESTED-4.

### Tests (2)

- `test_subagent_density_tier_collapses_to_compact` — set `collapsed=True` → `density_tier == COMPACT`
- `test_subagent_density_tier_expands_to_default` — set `collapsed=False` after collapse → `density_tier == DEFAULT`

---

## NESTED-4 — `ChildPanel` parent subscription + re-resolve

### Problem

`ChildPanel.__init__` stores `_parent_subagent` but never subscribes to any density signal.
`set_compact(bool)` writes `_compact_mode` and toggles the `--compact` CSS class in parallel
with the `DensityResolver` watcher path (`_on_tier_change` → `collapsed` → `--compact` via
`watch_collapsed`). The two paths conflict on any block that has both a resolver outcome and
a `set_compact()` call.

### Fix

**4a.** In `ChildPanel.on_mount`, subscribe to parent `density_tier` if parent is a
`SubAgentPanel`:

```python
def on_mount(self) -> None:
    super().on_mount()
    # ... existing header._is_child setup ...
    from hermes_cli.tui.sub_agent_panel import SubAgentPanel
    if isinstance(self._parent_subagent, SubAgentPanel):
        self.watch(self._parent_subagent, "density_tier", self._on_parent_density_change)
        # Seed with current parent tier immediately.
        self._on_parent_density_change(self._parent_subagent.density_tier)
```

**4b.** Add `_on_parent_density_change` to `ChildPanel`.

> `_result_summary_v4` is the `ResultSummaryV4` dataclass stored on `ToolPanel` at completion
> time (set in `_completion.py`). It is `None` while the block is still live/streaming, and
> non-`None` once `_apply_complete_auto_collapse` has run at least once. It is used throughout
> NESTED-4 as the canonical "is this block complete?" sentinel.

```python
def _on_parent_density_change(self, tier: "DensityTier") -> None:
    from hermes_cli.tui.tool_panel.density import DensityTier
    clamp = tier if tier != DensityTier.DEFAULT else None
    self._parent_clamp_tier = clamp
    # Re-resolve with new clamp so the tier fires if it changed.
    # _apply_complete_auto_collapse is only valid post-completion; for pre-completion
    # blocks still streaming, apply clamp directly (resolver requires a result summary).
    if self._result_summary_v4 is not None:   # type: ignore[attr-defined]
        self._apply_complete_auto_collapse()
    else:
        # Block is still live. Pre-completion state is always DEFAULT.
        # Apply clamp directly — COMPACT and TRACE both collapse the block visually.
        if clamp is not None:
            self.set_compact(True)
        else:
            self.set_compact(False)
```

**4c.** Remove dead `action_compact_all` / `action_expand_all` coupling in `SubAgentPanel`:
these actions should now call `child._parent_clamp_tier = ...` and re-resolve, rather than
`set_compact()` directly. Update both actions:

```python
def action_expand_all(self) -> None:
    from hermes_cli.tui.child_panel import ChildPanel
    for child in self.query(ChildPanel):
        child._parent_clamp_tier = None
        if child._result_summary_v4 is not None:  # type: ignore[attr-defined]
            child._apply_complete_auto_collapse()
        else:
            child.set_compact(False)

def action_compact_all(self) -> None:
    from hermes_cli.tui.child_panel import ChildPanel
    from hermes_cli.tui.tool_panel.density import DensityTier
    for child in self.query(ChildPanel):
        child._parent_clamp_tier = DensityTier.COMPACT
        if child._result_summary_v4 is not None:  # type: ignore[attr-defined]
            child._apply_complete_auto_collapse()
        else:
            child.set_compact(True)
```

### Tests (7)

- `test_child_subscribes_to_parent_density_on_mount` — after mount, child has watch on parent density_tier
- `test_child_gets_seeded_clamp_on_mount` — if parent.density_tier==COMPACT at mount time, child._parent_clamp_tier==COMPACT
- `test_child_reresolves_when_parent_collapses` — parent.collapsed=True → child re-resolves, clamp applied
- `test_child_clears_clamp_when_parent_expands` — parent.collapsed=False → clamp cleared, child re-resolves
- `test_child_error_block_ignores_parent_compact_clamp` — is_error child, parent COMPACT → child stays DEFAULT
- `test_expand_all_action_clears_clamp` — action_expand_all fires → all children re-resolve with no clamp
- `test_compact_all_action_applies_clamp` — action_compact_all fires → all children clamp to COMPACT

---

## Implementation order

1. **NESTED-1** first — pure logic change to `density.py`; no widget deps; tests can run in isolation.
2. **NESTED-2** second — thread `parent_clamp` through existing DensityInputs construction sites; depends on NESTED-1 field existing.
3. **NESTED-3** third — add `density_tier` reactive to `SubAgentPanel`; no widget dep on ChildPanel.
4. **NESTED-4** last — depends on NESTED-2 (`_parent_clamp_tier` attribute) and NESTED-3 (`density_tier` reactive).

---

## Test file layout

```python
# tests/tui/test_r3_nested_density.py

class TestParentClampLogic:           # 4 tests — NESTED-1 pure resolver logic
class TestSubAgentDensityTier:        # 2 tests — NESTED-3 reactive wiring
class TestChildParentSubscription:    # 7 tests — NESTED-4 subscription + re-resolve
# Total: 13 tests
```

All tests use `types.SimpleNamespace` / `unittest.mock.MagicMock` for widgets. No full app
runs — resolver is pure logic; reactive watcher tests use Textual's `pilot` only for the
subscription test.
