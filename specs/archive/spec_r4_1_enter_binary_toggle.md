# Tool Call System — Enter Binary Toggle Spec (R4-1)

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** R4-1 [HIGH] from `docs/audit_tool_call_system_2026-04-27_round4.md`
**Test file:** `tests/tui/test_enter_binary_toggle.py`
**Estimated tests:** 10

---

## Summary

`Enter` and `D` currently run the same body — both cycle through DEFAULT → COMPACT → HERO. The hint pipeline labels Enter as `"toggle"` / `"expand"`, which is wrong for the second press (DEFAULT → COMPACT → HERO is not a toggle). Worse, `ChildPanel` overrides `action_toggle_collapse` to a true boolean toggle (`self.collapsed = not self.collapsed`), so the same key has two different semantics depending on whether the focused widget is a top-level `ToolPanel` or a nested `ChildPanel`. This spec narrows `Enter` to a binary expand/collapse and leaves `D` as the explicit power-user cycle. After this change, the hint pipeline tells the truth on every press, and the `ChildPanel` override becomes redundant.

This is a **HIGH** finding because the inconsistency is on a top-level affordance (Enter is the most-pressed key in any list-like surface) and the hint copy actively lies about behaviour. The fix is small and well-bounded.

---

## R4-1A — Narrow `action_toggle_collapse` to a binary expand/collapse

### Problem

`hermes_cli/tui/tool_panel/_actions.py:46–88` (current `action_toggle_collapse`):

```python
def action_toggle_collapse(self) -> None:
    from hermes_cli.tui.tool_panel.density import DensityTier
    cycle = (DensityTier.DEFAULT, DensityTier.COMPACT, DensityTier.HERO)
    # ... resolves next tier in cycle, sets override, runs resolver, flashes
```

This is a 3-way cycle. It is *also* the body of `D`-bound `action_density_cycle` (per Round 3 H-4 / P-9). Two keys, one body, mismatched microcopy on Enter.

User-visible failure mode (audit Round 4, R4-1): from DEFAULT, two Enter presses leave the user at HERO (not back at DEFAULT). For HERO-ineligible blocks (kind=shell, terminal <100 cols, body >8 lines), the second Enter cycles to HERO and the resolver immediately rejects with a warning flash `"hero unavailable — kind shell not eligible"`. Either outcome contradicts the `"expand"` / `"toggle"` label.

### Fix

Rewrite `action_toggle_collapse` (`_actions.py:46–88`) as a true binary toggle, delegating the cycle work to `D`. The tail-panel dismissal guard at the top of the current method (lines 47–53) must be preserved — Enter dismisses a visible tail panel first and returns; if no tail is open it proceeds to the density logic.

```python
def action_toggle_collapse(self) -> None:
    # Dismiss a visible tail panel first; Enter has no density effect while tail is open.
    block = getattr(self, "_block", None)
    tail = getattr(block, "_tail", None) if block is not None else None
    if tail is not None and tail.has_class("--visible"):
        tail.remove_class("--visible")
        if hasattr(tail, "dismiss"):
            tail.dismiss()
        return

    from hermes_cli.tui.tool_panel.density import DensityInputs, DensityTier
    from hermes_cli.tui.services.tools import ToolCallState

    current = self._resolver.tier  # type: ignore[attr-defined]
    if current == DensityTier.COMPACT:
        target = DensityTier.DEFAULT
        flash_label = "expanded"
    else:
        # DEFAULT, HERO, TRACE all collapse to COMPACT.
        target = DensityTier.COMPACT
        flash_label = "collapsed"

    self._user_collapse_override = True   # type: ignore[attr-defined]
    self._user_override_tier = target     # type: ignore[attr-defined]
    self._auto_collapsed = False          # type: ignore[attr-defined]

    _vs = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
    phase = _vs.state if _vs is not None else ToolCallState.DONE
    _vs_kind = getattr(_vs, "kind", None) if _vs is not None else None
    kind = _vs_kind.kind if _vs_kind is not None else None
    _size = getattr(self, "size", None)
    width = _size.width if _size is not None else 0
    inputs = DensityInputs(
        phase=phase,
        is_error=self._is_error(),
        has_focus=False,
        user_scrolled_up=False,
        user_override=True,
        user_override_tier=target,  # type: ignore[arg-type]
        body_line_count=self._body_line_count(),  # type: ignore[attr-defined]
        threshold=0,
        row_budget=None,
        kind=kind,
        parent_clamp=self._parent_clamp_tier,  # type: ignore[attr-defined]
        width=width,
    )
    self._resolver.resolve(inputs)  # type: ignore[attr-defined]
    self._flash_header(flash_label, tone="info")
```

Drop the `_next_tier_in_cycle` call entirely from this action (it stays alive for `action_density_cycle`). No HERO-rejection warning is needed — this action never targets HERO, so the `if requested_tier == HERO` post-resolve check can be removed.

`HERO` and `TRACE` both collapse to `COMPACT` on Enter (not toggle to DEFAULT) because the user is asking for the *opposite* of "show me more"; if they want to step gently through the tiers, the explicit `D` is there. This keeps Enter as a 2-state machine: COMPACT ↔ NOT-COMPACT, with NOT-COMPACT defaulting to DEFAULT on expand.

### Behavior table

| Current tier | Enter target | Flash label | D target | D flash |
|--------------|--------------|-------------|----------|---------|
| DEFAULT      | COMPACT      | `collapsed` | COMPACT  | (existing) |
| COMPACT      | DEFAULT      | `expanded`  | HERO     | (existing) |
| HERO         | COMPACT      | `collapsed` | DEFAULT  | (existing) |
| TRACE        | COMPACT      | `collapsed` | DEFAULT  | (existing) |

The Enter column is now fully deterministic and matches the hint label one-to-one. The D column is unchanged from today's `action_density_cycle`; this spec does not touch it.

### Tests (4)

All action tests stub `_resolver.resolve` (as a `MagicMock`) and `_flash_header` (as a `MagicMock`). Assert that `_user_collapse_override`, `_user_override_tier`, and `_auto_collapsed` were set correctly, `_resolver.resolve` was called once, and `_flash_header` was called with `(flash_label, tone="info")`.

- `test_enter_from_default_collapses_to_compact` — resolver at DEFAULT, fire Enter; assert `_user_override_tier == COMPACT`, `_user_collapse_override is True`, `_auto_collapsed is False`, `_flash_header` called with `("collapsed", tone="info")`.
- `test_enter_from_compact_expands_to_default` — resolver at COMPACT, fire Enter; assert `_user_override_tier == DEFAULT`, `_flash_header` called with `("expanded", tone="info")`.
- `test_enter_from_hero_collapses_to_compact` — resolver at HERO, fire Enter; assert `_user_override_tier == COMPACT` (not DEFAULT), `_flash_header` called with `("collapsed", tone="info")`.
- `test_enter_from_trace_collapses_to_compact` — resolver at TRACE, fire Enter; assert `_user_override_tier == COMPACT`, `_flash_header` called with `("collapsed", tone="info")`.

---

## R4-1B — Hint pipeline labels Enter with the actual next state

### Problem

`hermes_cli/tui/tool_panel/_actions.py:677–686` (current `_collect_hints` Enter branch) emits one of:
- `("Enter", "toggle")`
- `("Enter", "expand")`

The `"expand"` branch fires when `self.collapsed` is True. The `"toggle"` branch fires otherwise — and the user reads "toggle" then watches the tier go from DEFAULT to COMPACT to HERO, which is plainly not a toggle.

### Fix

Collapse the three non-streaming Enter branches into one. The streaming branch (`if _block_streaming: primary.append(("Enter", "follow"))`) is **untouched**. Only the `elif collapsed / elif is_error / else` branches change:

```python
# inside _collect_hints — replace the three non-streaming branches:
if _block_streaming:
    primary.append(("Enter", "follow"))
    primary.append(("f", "tail"))
else:
    # Binary: COMPACT → "expand"; everything else → "collapse".
    enter_label = "expand" if getattr(self, "collapsed", False) else "collapse"
    primary.append(("Enter", enter_label))
    if self._is_error():
        primary.append(("r", "retry"))
    else:
        primary.append(("y", "copy"))
```

Enter stays in `primary` (not demoted to contextual). The secondary hint (`"retry"` on error, `"copy"` otherwise) is preserved. `self.collapsed` is already `True` when `tier == COMPACT` (set by `_core.py:353`), so it is the canonical source; no `_resolver.tier` import needed. The microcopy contract from concept.md (verb-first, lowercase, ≤14 chars) holds: `"expand"` (6) and `"collapse"` (8) both fit.

### Tests (3)

All hint tests inspect the `primary` list returned by `_collect_hints`. Stub `_resolver.tier` and `self.collapsed` via a `SimpleNamespace` fixture. Assert that no `("Enter", "toggle")` appears in either list.

- `test_hint_label_collapse_when_default` — panel at DEFAULT (`collapsed=False`), `_collect_hints` primary list contains `("Enter", "collapse")`; neither `("Enter", "toggle")` nor `("Enter", "expand")` present.
- `test_hint_label_expand_when_compact` — panel at COMPACT (`collapsed=True`), primary list contains `("Enter", "expand")`.
- `test_hint_label_collapse_when_hero_or_trace` — panel at HERO and at TRACE (both `collapsed=False`), primary reads `("Enter", "collapse")` in both cases (parametrized).

---

## R4-1C — `ChildPanel` no longer overrides `action_toggle_collapse`

### Problem

`hermes_cli/tui/tool_panel/_child.py:70–71`:

```python
def action_toggle_collapse(self) -> None:
    self.collapsed = not self.collapsed
```

This was a workaround for the parent's 3-way cycle — `ChildPanel` wanted real toggle semantics but the parent didn't provide them. After R4-1A, the parent provides exactly the right semantics. The override is now redundant *and* wrong — it bypasses the resolver, the override flag, and the feedback flash, so a user toggling a child block sees no flash and the resolver never learns about the user's intent.

### Fix

Delete the override entirely. `ChildPanel` inherits the parent's binary toggle, gets the flash, and goes through the resolver. One file change, one test deletion in any pre-existing child-collapse test plus a parity test below.

### Tests (3)

`test_childpanel_enter_matches_toolpanel_semantics` and `test_childpanel_enter_uses_resolver_path` require instantiating a `ChildPanel`; use a minimal `App` wrapper (not `HermesApp` — it crashes with VarSpec errors during `run_test()`). `test_childpanel_no_local_action_override` needs no mount at all.

- `test_childpanel_enter_matches_toolpanel_semantics` — instantiate a `ChildPanel` inside a minimal App wrapper, stub `_resolver.resolve` and `_flash_header`; drive Enter at DEFAULT / COMPACT / HERO; assert tier transitions match the table in R4-1A and `_flash_header` was called with `"collapsed"` / `"expanded"` accordingly.
- `test_childpanel_enter_uses_resolver_path` — same minimal App setup; fire Enter once; assert `_user_override_tier` is set and `_user_collapse_override is True` (went through resolver path, not `self.collapsed = not self.collapsed`); assert `_flash_header` was called.
- `test_childpanel_no_local_action_override` — pure `inspect` call, no widget mount. `inspect.getmro(ChildPanel)` confirms `action_toggle_collapse` resolves on `ToolPanel` (or a mixin), not on `ChildPanel` itself.

---

## Non-goals

- **Do not touch `D` / `action_density_cycle`.** That's the explicit cycle path and is functioning correctly. Keep HERO reachable only via `D`.
- **Do not change the four-tier cycle.** The HG-5 finding (concept.md says 4-tier, code cycles 3) is its own concern; address it in a follow-up spec.
- **Do not change the microcopy contract.** `"collapse"` and `"expand"` both already comply.
- **Do not unify the override flags.** `_user_override_tier` already covers Enter and D. The flag plumbing is fine; only the action body changes.

---

## Implementation order

1. **R4-1A first.** Rewrite the action body. The hint pipeline still says `"toggle"` after this step, which is now *less* wrong than the cycle behaviour, so the system is monotonically improving even mid-rollout.
2. **R4-1B second.** Update hint labels. After this step every hint matches the action; user-visible parity is fully restored.
3. **R4-1C last.** Delete `ChildPanel`'s override. Done last because it is the smallest change with the largest blast radius (any test that asserted the old `self.collapsed = not self.collapsed` direct-mutation behaviour will break here, and it's easier to find those failures after the parent semantics have settled).

---

## Test file layout

```python
# tests/tui/test_enter_binary_toggle.py

class TestEnterAction:
    """R4-1A: action_toggle_collapse is a binary toggle."""
    # 4 tests

class TestEnterHintLabel:
    """R4-1B: hint label flips with current tier."""
    # 3 tests

class TestChildPanelParity:
    """R4-1C: ChildPanel inherits parent's Enter semantics."""
    # 3 tests
# Total: 10 tests
```

All tests use targeted mocks; no full app run. Action tests (`TestEnterAction`, `TestChildPanelParity`) stub `_resolver.resolve` and `_flash_header` with `MagicMock`; assert call args and flag values (`_user_collapse_override`, `_user_override_tier`, `_auto_collapsed`). Hint tests (`TestEnterHintLabel`) stub `self.collapsed` and `self._is_error()` with `SimpleNamespace`/`MagicMock`; inspect `_collect_hints()` return values directly — check the `primary` list, not `contextual`. The MRO test in `TestChildPanelParity` is a pure `inspect` call with no widget mount.

---

## Concept doc updates

`concept.md:581` already documents the intended semantics:

> `Enter` | toggle ToolGroup expand/collapse | DENSITY (group only) | (ML-4)

The "(group only)" caveat referred to `ChildPanel`'s old override. After this spec, Enter is the binary toggle for **every** panel (parent and child), so the parenthetical can be relaxed. Update the row to:

> `Enter` | toggle expand/collapse (binary) — `D` for full density cycle | DENSITY (override) | binary on every panel; HERO reachable only via D

Add to the `## Changelog` section at the end of `concept.md`:

```
### v3.6 — 2026-04-27 — R4-1: Enter binary toggle
Enter is now a 2-state machine (COMPACT ↔ NOT-COMPACT). ChildPanel override deleted;
hint labels read "expand"/"collapse" matching action. HERO reachable only via D.
```

(If `spec_streaming_legibility_rhythm.md` lands first and bumps to v3.6, this entry becomes v3.7. Either order works.)
