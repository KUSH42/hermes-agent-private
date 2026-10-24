# Tool Block — Density Resolver Residual Hardening Spec (v2)

**Status:** APPROVED
**Date:** 2026-04-26 (rework of 2026-04-25 v1)
**Branch base:** `feat/textual-migration`
**Line refs as of:** HEAD `b6f2ac6e4` (post DU-1 / DU-3 / DU-4 / LL-1 / LL-3)
**Depends on:** spec1 (`spec1-density-tier-realization.md`) — IMPLEMENTED; DU/LL spec series — IMPLEMENTED
**Addresses:** Tool block axis audit H6, M1, M9 — residual subset only
**Test file:** `tests/tui/test_density_resolver_single_write.py`
**Estimated tests:** 18 (4 DR-1 + 6 DR-2 + 5 DR-3 + 3 DR-4)

---

## Why this spec was reworked

The v1 of this spec (`Status: APPROVED`, dated 2026-04-25) was written against the post-spec1 surface and proposed a `notify_subscribers` fan-out API on `DensityResolver`, mirror demotion of `_auto_collapsed` / `_user_collapse_override`, and a footer routing rebuild via subscriber methods. Pre-flight verification on `b6f2ac6e4` revealed those goals had **already been realized by parallel work** (DU-1 introduced `LayoutDecision`; DU-3 collapsed the resolver into `ToolBlockLayoutResolver`; LL-1 routed flash; LL-3 wrote `density_reason` on the axis bus; the centralized fan-out lives in `ToolPanel._apply_layout`). Implementing v1 verbatim would unwind the existing `_apply_layout` architecture and risk regressing LL-1 / DU-1 / DU-4.

This v2 retires the redundant DRs and ships the **residual** fixes that are still genuinely missing:

- **Retired:** DR-A (subscriber API rebuild) — `_apply_layout` is already the single fan-out point at `_core.py:302-359`. Body geometry, footer ownership, axis-bus mirror, density_reason, flash, reactives, header tier mirror — all atomic in one method.
- **Retired:** DR-B (mirror demotion of `_auto_collapsed`) — already derived in `_apply_layout:342-344`.
- **Retired:** DR-E (legacy-flag reader audit) — moot once DR-A/DR-B are retired.
- **Kept and rebased:** DR-C (scroll beats COMPACT user-override) → DR-1 below.
- **Kept and rebased:** DR-D (`_collect_density_inputs` helper) → DR-3 below; updated to **3 inline sites**, not 2 (`_actions.py:62`, `_actions.py:94`, `_completion.py:338`).
- **New:** DR-2 — divergence-reset for `_user_override_tier`. The real bug surfaced by reading the code: `action_toggle_collapse` at `_actions.py:79-80` flashes "hero unavailable" but does **not** clear `_user_override_tier`; the rejected HERO request stays pinned to the panel and replays on every subsequent auto-resolve. `action_density_trace` at `_actions.py:113-122` already clears symmetrically; the DR generalizes that rule.
- **New:** DR-4 — production-write lint, scoped to the **reactive** tier-derived state (`collapsed`, `density`) only. The legacy override flags (`_user_collapse_override`, `_user_override_tier`, `_auto_collapsed`) are *intentionally* still imperatively-written by action handlers in this codebase (because `_user_collapse_override` is the "user has spoken" memory, not a tier mirror). Linting them would generate unfixable false positives.

No widget API breaks. No spec1 amendment is implied (see DR-1 cross-spec note).

---

## Pre-flight verification (gate before implementation)

Run on the target branch. Each command must succeed; abort on first failure.

```bash
cd <repo>
git fetch && git checkout feat/textual-migration

# Resolver surface — confirms DU-3 shim is intact and aliases match what spec assumes.
python -c "
from hermes_cli.tui.tool_panel.density import (
    DensityTier, DensityResult, DensityInputs, LayoutInputs,
    LayoutDecision, DensityResolver, ToolBlockLayoutResolver,
)
assert DensityResolver is ToolBlockLayoutResolver
assert DensityInputs is LayoutInputs
print('resolver surface ok')
"

# _apply_layout exists and has the expected ownership shape.
git grep -q -E '(^|\W)def _apply_layout\b' -- hermes_cli/tui/tool_panel/_core.py \
    || { echo "MISSING: _apply_layout"; exit 1; }
git grep -q -E '(^|\W)def _on_tier_change\b' -- hermes_cli/tui/tool_panel/_core.py \
    || { echo "MISSING: _on_tier_change"; exit 1; }

# Three inline DensityInputs construction sites — DR-3 baseline.
python -c "
import subprocess
out = subprocess.run(
    ['git', 'grep', '-n', 'DensityInputs(', '--', 'hermes_cli/tui/tool_panel/'],
    capture_output=True, text=True, check=True,
).stdout.splitlines()
sites = [l for l in out if not l.startswith('hermes_cli/tui/tool_panel/density.py')
                       and not l.startswith('hermes_cli/tui/tool_panel/layout_resolver.py')]
assert len(sites) == 3, f'expected 3 inline sites, found {len(sites)}: {sites}'
print('DR-3 baseline ok:', sites)
"

# DR-1 baseline — current _compute_tier ordering still has user_override beats scroll.
git grep -q 'inp.user_override and inp.user_override_tier is not None' \
    -- hermes_cli/tui/tool_panel/layout_resolver.py \
    || { echo "MISSING: user_override branch in _compute_tier — spec assumptions stale"; exit 1; }

# DR-2 baseline — confirm action_toggle_collapse currently does NOT clear
# _user_override_tier on HERO rejection. If it already does, DR-2 is moot.
echo "--- inspect action_toggle_collapse rejection handling ---"
sed -n '79,82p' hermes_cli/tui/tool_panel/_actions.py

# DR-4 baseline — surface the current set of self.collapsed/self.density writes
# in the tool_panel package. Spec assumes exactly these 7 sites: _actions.py:900
# (DR-4a target), _child.py:71 (out-of-scope different class), _completion.py:377
# (acknowledged exception), and 4 in _core.py (allowed). New entries mean a new
# direct-write escape that needs a spec amendment before DR-4 can land.
echo "--- DR-4 baseline writes ---"
git grep -nP '\bself\.(collapsed|density)\s*=(?!=)' -- hermes_cli/tui/tool_panel/
```

If any check fails, **stop**. The branch surface has shifted; re-author this spec against the new HEAD before continuing.

---

## Background — what `_apply_layout` already owns (no spec changes here)

For reviewer context only. This section documents the existing centralized fan-out so reviewers can confirm DR-A/DR-B retirement is justified. **Do not** edit this code as part of this spec.

`ToolPanel._apply_layout(decision)` at `_core.py:302-359` runs on the Textual message thread (asserted via `_thread_id` check, line 315) and atomically:

1. Writes `density` axis on the view-state via `set_axis(vs, "density", decision.tier)` (line 322); writes `vs.density_reason` (LL-3, line 328).
2. Posts the `FlashMessage` for tier transitions (LL-1, line 337).
3. Writes the reactive triplet — `self.density`, `self.collapsed`, `self._auto_collapsed` (lines 340-344). `_auto_collapsed` is **already derived** from `(tier == COMPACT) and not self._user_collapse_override`, eliminating a separate mirror write.
4. Owns footer state: `_show_all_artifacts` reset on COMPACT entry, `_rebuild_chips`, `set_density(tier)`, and `display = decision.footer_visible` (lines 346-353). `watch_collapsed` no longer toggles footer.
5. Mirrors tier to the header (`header._density_tier`, line 358) and refreshes.

`watch_collapsed` at `_core.py:236-270` is restricted to: visible-start save/restore (236-253), body container display toggle (255-257), layout class swap (259-264), header refresh (266-268), collapsed-strip refresh (270). All bool-keyed layout sync; no tier-keyed decisions.

`_on_tier_change` at `_core.py:287-301` is a thin adapter — the resolver emits a tier; the panel synthesizes a `LayoutDecision(reason="auto")` and calls `_apply_layout`.

---

## DR-1 — Scroll precedence over user COMPACT override

### Problem

The user-override branches at `layout_resolver.py:266-282` within `_compute_tier` (function starts at line 252):

```python
elif inp.user_override and inp.user_override_tier == DensityTier.HERO:
    # ... HERO eligibility gate ...
    reason = "user"
elif inp.user_override and inp.user_override_tier is not None:
    base = inp.user_override_tier            # line 279
    reason = "user"
elif inp.user_scrolled_up:
    base = DensityTier.DEFAULT
```

A user who manually collapsed (override = COMPACT) and then scrolls up to read prior content sees the body stay hidden — `user_override_tier == COMPACT` wins over `user_scrolled_up`. The scroll signal is the canonical "I want to read content" gesture and should override the COMPACT request.

### Fix

Modify the second user-override branch (line 278-280):

```python
elif inp.user_override and inp.user_override_tier is not None:
    if (inp.user_scrolled_up
            and inp.user_override_tier == DensityTier.COMPACT):
        base = DensityTier.DEFAULT  # scroll signal beats COMPACT-override
        reason = "user"             # still attributable to the user override
    else:
        base = inp.user_override_tier
        reason = "user"
```

DEFAULT, HERO, TRACE overrides remain unaffected — those are explicit "I want this tier" requests, and scroll does not invalidate them. The HERO branch above (line 266) is unchanged. Modal guards (`is_error`, STREAMING/STARTED, has_focus) at lines 259-265 evaluate **before** the override branch; scroll has no effect inside those branches and DR-1 does not change that.

### Behavior table

`is_error=False`, phase=DONE, has_focus=False (modal guards inactive):

| user_override | tier requested | scrolled_up | resolved | reason |
|---------------|----------------|-------------|----------|--------|
| True          | COMPACT        | False       | COMPACT  | user   |
| True          | COMPACT        | True        | DEFAULT  | user (DR-1) |
| True          | DEFAULT        | True        | DEFAULT  | user   |
| True          | HERO (eligible)| True        | HERO     | user   |
| True          | TRACE          | True        | TRACE    | user   |
| False         | —              | True        | DEFAULT  | auto   |

`reason="user"` is preserved on the DR-1 case because the user did initiate the override; the scroll signal modulates which tier the override resolves to, not the attribution. Header / flash code reading `density_reason` is unaffected.

### Cross-spec note

Spec1 line 35 ("Override beats scroll") is narrowed by DR-1 for the COMPACT case. Spec1 is `IMPLEMENTED`; its body is immutable, but a forward-link amendment has been appended to `spec1-density-tier-realization.md` under the new `## Amendments (post-IMPLEMENTED)` section so a reader landing on spec1 first finds the cross-reference. The amendment does not modify spec1's IMPLEMENTED claims — it only documents the spec2 DR-1 narrowing.

### Tests (4) — pure resolver, no Textual

```python
class TestScrollOverridePrecedence:
    # All cases construct LayoutInputs directly and call resolver.resolve_full().
```

- `test_scroll_invalidates_compact_override` — `user_override=True, user_override_tier=COMPACT, user_scrolled_up=True, is_error=False, phase=DONE, has_focus=False` → tier=DEFAULT, reason="user".
- `test_scroll_does_not_invalidate_hero_override` — same with `user_override_tier=HERO`, eligible kind/line-count → tier=HERO, reason="user".
- `test_modal_guard_beats_dr1_branch` — `is_error=True, user_override_tier=COMPACT, user_scrolled_up=True` → tier=DEFAULT, reason="error_override". Asserts the modal-guard branch fires *before* the override branch, so DR-1's clause never executes.
- `test_scroll_does_not_invalidate_default_or_trace_overrides` — parametrized over `user_override_tier in (DEFAULT, TRACE)` with `user_scrolled_up=True`; asserts tier == requested override and reason="user". Locks the behavior table at lines 147 and 149.

---

## DR-2 — Divergence-reset for `_user_override_tier` after rejection

### Problem

`action_toggle_collapse` at `_actions.py:43-80`:

```python
requested_tier = self._next_tier_in_cycle(self._resolver.tier)
self._user_collapse_override = True
self._user_override_tier = requested_tier      # line 56 — written eagerly
self._auto_collapsed = False
# ... build inputs ...
self._resolver.resolve(inputs)                 # line 78
if requested_tier == DensityTier.HERO and self._resolver.tier != DensityTier.HERO:
    self._flash_header("hero unavailable", tone="warning")  # line 80
    # NOTE: does NOT clear _user_override_tier
```

When the user requests HERO but eligibility fails (`kind not in _HERO_KINDS`, `body_line_count == 0`, `body_line_count > _HERO_MAX_LINES`), the resolver returns DEFAULT, but `_user_override_tier` retains `HERO`. On every subsequent auto-resolve (`_completion.py:338-350` reads `self._user_override_tier` directly into `inputs.user_override_tier`), the rejected HERO request replays through the resolver, gets rejected again, and the panel stays pinned to a request the resolver will never honor. The auto-only width gate (`layout_resolver.py:290`, comment "DU-4: width gate blocks auto-promote, never user override") does **not** apply to user override and is not part of this rejection set.

`action_density_trace` at `_actions.py:111-122` already implements a 3-case rejection-clear for TRACE: (i) `is_error` → clear + flash "trace unavailable — block errored"; (ii) `phase in (STREAMING, STARTED)` → keep + flash "trace pending — block still streaming"; (iii) else → clear + flash "trace unavailable". The fix gives `action_toggle_collapse` the same 3-case pattern, scoped to HERO requests only.

### Fix scope: HERO-only

Of the three tiers `_next_tier_in_cycle` can produce (DEFAULT, COMPACT, HERO), only HERO has eligibility gates that produce a *permanent* mismatch the resolver will never honor on replay. COMPACT and DEFAULT requests are honored unconditionally except by modal guards (`is_error`, STREAMING/STARTED, `has_focus`, `user_scrolled_up` for the DR-1 case) — all of which are state the user expects to clear naturally. Pinning a COMPACT preference *across* a transient guard is the desired behavior (when the guard clears, auto-resolve replays the COMPACT request and the user gets what they asked for). DR-2 therefore does **not** clear on COMPACT/DEFAULT mismatch.

This scoping is what avoids a regression in the DR-1 ↔ DR-3 ↔ DR-2 interaction: a user pressing collapse-toggle while scrolled up (DR-3 helper reads live scroll → DR-1 demotes COMPACT-request to DEFAULT → request≠resolved) is *not* HERO, so DR-2 does not fire, the COMPACT preference is preserved, and on next auto-resolve when the user has scrolled back down the panel collapses as requested. See DR-3 §"Behavior-change disclosure" for the full trace.

### Fix — `action_toggle_collapse`

Replace the existing `if requested_tier == HERO and self._resolver.tier != HERO: self._flash_header("hero unavailable", ...)` block (`_actions.py:79-80`) with:

```python
self._resolver.resolve(inputs)
if requested_tier == DensityTier.HERO and self._resolver.tier != DensityTier.HERO:
    if inputs.is_error:
        self._flash_header("hero unavailable — block errored", tone="warning")
        self._user_collapse_override = False
        self._user_override_tier = None
    elif inputs.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
        self._flash_header("hero pending — block still streaming", tone="warning")
        # Flags stay set; post-completion resolve will promote to HERO if eligible.
    else:
        self._flash_header("hero unavailable", tone="warning")
        self._user_collapse_override = False
        self._user_override_tier = None
```

This is structurally identical to the existing TRACE block (`_actions.py:111-122`). `action_density_trace` is **not** restructured by DR-2 — it already has the canonical shape; modifying it would create churn for no benefit. The two action handlers each carry their own copy of the 3-case dispatch. Extracting a helper is rejected: the helper would need per-tier flash strings (`"hero unavailable" / "hero pending..." / "hero unavailable — block errored"` vs the TRACE equivalents), which makes the call site as long as the inline form. If a third tier ever joins the cycle and needs the same pattern, factor at that point.

### Inputs to the rejection check

The check uses `self._resolver.tier` after `resolve(inputs)` (the resolver auto-fires listeners on tier change at `layout_resolver.py:222-226`, so `tier` reflects the post-resolve value), the `requested_tier` local, and `inputs.is_error` / `inputs.phase` (already on the `LayoutInputs` instance built two lines earlier — no extra reads). It does **not** read `result.reason`, because the resolver's `resolve()` returns only the tier and discards the reason. Reading `resolve_full(...).reason` would be cleaner but `_apply_layout` is wired to `resolve()`'s tier-only path; switching the action handlers to `resolve_full()` is out of scope here — the input-field comparison is sufficient.

### Why not move the override flags into the resolver

A cleaner-looking alternative is to have the resolver own `_user_override_tier` and clear it itself on rejection. Rejected for two reasons: (a) the resolver is a pure function module (`layout_resolver.py`) — its `LayoutInputs`-in / `LayoutDecision`-out shape is unit-testable in isolation precisely because it carries no per-panel state; coupling it to one panel's flags would force test fixtures to fabricate panel state for every resolver test; (b) the rejection-clear is action-handler policy — `action_toggle_collapse` and `action_density_trace` want different flash text and different transient-vs-permanent rules (see TRACE's STREAMING special-case), and a future cycle-extension may add tiers with their own policies. Per-tier policy belongs at the action call site, not in the resolver.

### Tests (6) — partially-mounted ToolPanel constructed inline (mirror the existing pattern in `tests/tui/test_tool_panel.py:590` — direct `ToolPanel(...)` instantiation; there is no shared `_make_panel` fixture in this file)

- `test_toggle_hero_rejected_clears_override_tier` — panel with kind=PLAIN (not in `_HERO_KINDS`), `is_error=False`, `phase=DONE`; call `action_toggle_collapse` until `requested_tier == HERO`; resolver returns DEFAULT; assert `_user_override_tier is None`, `_user_collapse_override is False`, flash text "hero unavailable". Then call `_apply_complete_auto_collapse` and assert the resolver was *not* called with `user_override_tier=HERO` (proving no replay).
- `test_toggle_hero_streaming_keeps_override_for_replay` — set view-state phase to STREAMING; user requests HERO; resolver returns DEFAULT (modal guard); assert `_user_override_tier == HERO` and `_user_collapse_override is True` (transient — request stays on file); assert flash text is "hero pending — block still streaming".
- `test_toggle_hero_error_clears_override` — panel with `is_error=True`; user requests HERO; resolver returns DEFAULT (error_override branch); assert `_user_override_tier is None`, `_user_collapse_override is False`; assert flash text is "hero unavailable — block errored". Mirrors the existing TRACE error-case at `_actions.py:113-115`.
- `test_toggle_compact_scrolled_keeps_override_no_clear` — DEFAULT panel scrolled up; cycle picks COMPACT; DR-1 makes resolver return DEFAULT; assert `_user_override_tier == COMPACT`, `_user_collapse_override is True`, no flash. Validates DR-2's HERO-only scoping: COMPACT mismatch from DR-1 does not trigger rejection-clear, preserving the user's COMPACT preference for replay after scroll-down.
- `test_toggle_hero_eligible_keeps_override` — panel with `kind in _HERO_KINDS`, eligible body_line_count, `is_error=False`, `phase=DONE`; cycle picks HERO; resolver returns HERO; assert `_user_override_tier == HERO`, `_user_collapse_override is True`, no flash. Positive case for DR-2: when HERO is granted, the override is *not* cleared.
- `test_toggle_hero_parent_clamped_clears_override` — panel with `_parent_clamp_tier=DensityTier.COMPACT` (e.g. nested in a SubAgentPanel that clamps children to COMPACT); user requests HERO; resolver returns at most COMPACT after `_apply_parent_clamp`; assert `_user_override_tier is None`, `_user_collapse_override is False`, flash text "hero unavailable". Closes the third permanent-rejection path called out in DR-3 §"HERO + has_focus" rationale.

---

## DR-3 — `_collect_density_inputs` helper for the three inline sites

### Problem

`LayoutInputs` (alias `DensityInputs`) is constructed inline at three call sites. Each duplicates the same boilerplate — view-state lookup, kind extraction, `_result_summary_v4.is_error` read, `_body_line_count()` call, `parent_clamp=self._parent_clamp_tier`, `row_budget=None`. New tiers (TRACE arrived in spec1) and new fields (`parent_clamp`, `width`, `user_collapsed`, `has_footer_content` arrived in DU-1/DU-3/DU-4) have already required updates at every site; further additions multiply the drift surface.

Sites (verified at pre-flight):

1. `_actions.py:62-77` — `action_toggle_collapse`. Hardcodes `user_scrolled_up=False`, `threshold=0`, `has_focus=False`.
2. `_actions.py:94-109` — `action_density_trace`. Hardcodes `user_scrolled_up=False`, `threshold=0`, `has_focus=False`.
3. `_completion.py:338-350` — `_apply_complete_auto_collapse`. Reads `user_scrolled_up` live from `output_panel._user_scrolled_up`; uses real `threshold` from category defaults; sets `user_override` from `self._user_collapse_override`.

The two action sites and the auto-resolve site differ in what they treat as live vs hardcoded. The helper centralizes the live reads while letting callers override fields that depend on the call's intent (`user_override`, `user_override_tier`, `threshold`).

### Fix

Add private helper on `ToolPanel` in `_core.py` (alongside `_lookup_view_state`):

```python
def _collect_density_inputs(
    self,
    *,
    user_override: bool = False,
    user_override_tier: "DensityTier | None" = None,
    threshold: "int | None" = None,
) -> "LayoutInputs":
    """Build LayoutInputs from current panel state.

    INVARIANT: callers passing user_override=True MUST pass an explicit
    user_override_tier. Auto-resolve callers (user_override=False) may omit
    user_override_tier; the helper falls back to self._user_override_tier
    so an on-file user request from a previous toggle survives an interleaved
    auto-resolve. Callers may override `threshold` for category-specific rules
    (e.g. diff results use 20 instead of the category default).
    """
    from hermes_cli.tui.tool_panel.density import LayoutInputs
    from hermes_cli.tui.services.tools import ToolCallState
    # DensityTier is referenced only in stringified annotations; no runtime import needed.

    if user_override and user_override_tier is None:
        raise ValueError(
            "user_override=True requires an explicit user_override_tier"
        )

    vs = self._view_state or self._lookup_view_state()
    phase = vs.state if vs is not None else ToolCallState.DONE
    kind_obj = getattr(vs, "kind", None) if vs is not None else None
    kind = kind_obj.kind if kind_obj is not None else None

    is_error = bool(
        getattr(self._result_summary_v4, "is_error", False)
        if self._result_summary_v4 else False
    )
    if threshold is None:
        threshold = self._category_default_collapsed_lines()

    # Auto-resolve: fall back to on-file override tier from a prior toggle.
    effective_override_tier = (
        user_override_tier if user_override
        else self._user_override_tier
    )

    return LayoutInputs(
        phase=phase,
        is_error=is_error,
        has_focus=False,  # caller-gated; see contract note below
        user_scrolled_up=self._is_user_scrolled_up(),
        user_override=user_override or self._user_collapse_override,
        user_override_tier=effective_override_tier,
        body_line_count=self._body_line_count(),
        threshold=threshold,
        row_budget=None,
        kind=kind,
        parent_clamp=self._parent_clamp_tier,
        width=(self.size.width if getattr(self, "size", None) is not None else 0),
        user_collapsed=self.collapsed,
        has_footer_content=self._has_footer_content(),
    )
```

**Caller contract for `has_focus=False`.** The helper hardcodes `has_focus=False` because both call paths gate on focus *before* calling: `_apply_complete_auto_collapse` early-returns at `_completion.py:328-331`; the action handlers run only when the panel is keyboard-focused (Textual binding semantics) and intentionally pass `False` so the resolver does not demote their request to DEFAULT via the `has_focus` modal-guard. New callers MUST honor the same contract — perform their own focus gate, or this hardcode will silently produce wrong inputs. If a future caller cannot gate, lift `has_focus` to a parameter at that point.

**`_has_footer_content` source.** `_has_footer_content` is defined on the `_ToolPanelCompletionMixin` (`_completion.py`); a separate `_has_footer_content` exists on `FooterPane` (`_footer.py`) and is unrelated. `ToolPanel` inherits the mixin's; this is a noop note, but called out so reviewers don't flag the duplicate.

Two new private helpers (also on `ToolPanel`):

```python
def _category_default_collapsed_lines(self) -> int:
    from hermes_cli.tui.tool_category import _CATEGORY_DEFAULTS, spec_for as _spec_for
    threshold = _CATEGORY_DEFAULTS[self._category].default_collapsed_lines
    try:
        spec = _spec_for(self._tool_name or "")
        if spec.primary_result == "diff":
            threshold = 20
    except Exception:
        _log.debug("spec_for failed for %r", self._tool_name, exc_info=True)
    return threshold

def _is_user_scrolled_up(self) -> bool:
    """Read live scroll state from the output panel.

    Mirrors the inline check at _completion.py:319-326. Acknowledged as a
    bridge — the proper fix is for output_panel to expose a public method;
    tracked separately."""
    try:
        output = self.app.query_one("#output-panel")
        return bool(getattr(output, "_user_scrolled_up", False))
    except Exception:
        # Panel may not be mounted (test harness, partial init); treating
        # as not-scrolled is the safe default per the bridge contract above.
        _log.debug("scroll lookup failed", exc_info=True)
        return False
```

### Migration of the three sites

`_actions.py:62-77` (`action_toggle_collapse`) becomes:

```python
inputs = self._collect_density_inputs(
    user_override=True,
    user_override_tier=requested_tier,
    threshold=0,  # irrelevant; override branch wins
)
```

`_actions.py:94-109` (`action_density_trace`) becomes the same shape with `user_override_tier=DensityTier.TRACE`.

`_completion.py:338-350` (`_apply_complete_auto_collapse`) becomes:

```python
inputs = self._collect_density_inputs()  # auto-resolve; defaults are correct
# threshold-via-spec_for is now inside _category_default_collapsed_lines.
```

The local `threshold = _CATEGORY_DEFAULTS[...].default_collapsed_lines` block (`_completion.py:310-317`) and the `user_scrolled_up`-reading block (`_completion.py:319-326`) are both removed — the helper does the same work. The `has_focus` early-return at `_completion.py:328-331` stays in `_apply_complete_auto_collapse` because the auto-resolve also sets `_should_auto_collapse = True` (panel state, not input field).

Incidental cleanup: the existing inline scroll-reading block at `_completion.py:325-326` uses a bare `except Exception: pass` with an unused `from textual.css.query import NoMatches` import. The DR-3 helper (`_is_user_scrolled_up`) replaces this with `except Exception: _log.debug("scroll lookup failed", exc_info=True); return False` plus a comment, satisfying the project rule on except-block discipline. This is a side-effect of the migration, called out so reviewers know the swallow is being upgraded rather than preserved.

### Behavior-change disclosure

Reading `_actions.py:69` and `:101`, both action sites currently hardcode `user_scrolled_up=False`. After DR-3 they read live state via `_is_user_scrolled_up()`. Combined with DR-1 and DR-2's HERO-only scoping:

| user gesture                                    | resolver returns | `_user_override_tier` after | flash | next auto-resolve replay |
|-------------------------------------------------|------------------|-----------------------------|-------|--------------------------|
| toggle to COMPACT, not scrolled                 | COMPACT          | COMPACT (set)               | none  | honored                  |
| toggle to COMPACT, scrolled up (DR-1 fires)     | DEFAULT          | COMPACT (preserved — DR-2 scope is HERO-only) | none | when scrolled back down, COMPACT replays and panel collapses |
| toggle to HERO, eligible, not scrolled          | HERO             | HERO (set)                  | none  | honored                  |
| toggle to HERO, eligible, scrolled up           | HERO             | HERO (set)                  | none  | honored — HERO branch ignores scroll (DR-1 narrows COMPACT only) |
| toggle to HERO, ineligible kind/lines (`is_error=False`, phase=DONE) | DEFAULT | None (cleared — DR-2 permanent) | "hero unavailable" | no replay — request retired |
| toggle to HERO, `is_error=True` (any phase)     | DEFAULT          | None (cleared — DR-2 permanent error) | "hero unavailable — block errored" | no replay |
| toggle to HERO, `is_error=False, phase=STREAMING` | DEFAULT        | HERO (preserved — DR-2 transient) | "hero pending — block still streaming" | post-completion: replays, may resolve HERO |

The COMPACT-while-scrolled row is the hinge: scroll *modulates* the panel's current view to DEFAULT (DR-1) while *preserving* the user's COMPACT preference (DR-2 HERO-only scoping) — not silently dropping it. There is no flash because the request is not rejected, only deferred until the user scrolls back down. This is the consistent interaction between DR-1, DR-2, and DR-3.

### Additional widened inputs

DR-3 also threads `width=self.size.width` (with mount-guard fallback to 0), `user_collapsed=self.collapsed`, and `has_footer_content=self._has_footer_content()` into action-site `resolve()` calls. The current inline action sites rely on `LayoutInputs` dataclass defaults (`width=0`, `user_collapsed=False`, `has_footer_content=False`) for these fields. After DR-3 they are populated from live panel state. Three downstream effects:

- **`width`**: feeds the auto-path HERO width gate at `layout_resolver.py:290`. The user-override HERO branch (line 266) does *not* read width, so user-toggle behavior is unchanged. Auto-resolve already received live `width` via the existing pre-DR-3 inline construction at `_completion.py:338-350`, so its behavior is also unchanged.
- **`user_collapsed`** and **`has_footer_content`**: feed `LayoutDecision.footer_visible` inside `resolve_full()`. Action handlers call `resolve()` (tier-only path), which discards the decision; only `_on_tier_change` synthesizes its own `LayoutDecision` for `_apply_layout`. So action-site widened inputs are functionally moot today.

These widened inputs are intentional — keeping the helper's `LayoutInputs` shape uniform across all three call sites means a future field addition only has to be edited in one place. Reviewers should not be surprised by the input shape; the spec calls it out here so future readers don't re-derive that the action sites are not regressing.

### HERO + `has_focus`: why DR-2's HERO-clear is consistent

For COMPACT requests, DR-2's HERO-only scoping preserves the override across transient guards (STREAMING/STARTED/has_focus) so the request replays when the guard clears. For HERO requests, only STREAMING/STARTED can produce a transient mismatch the resolver might honor on retry: action handlers always pass `inputs.has_focus=False` (per the helper's caller-gating contract), so the `has_focus` modal-guard at `layout_resolver.py:264` never fires for HERO toggles, and a HERO-clear path for `has_focus` is structurally unreachable. The remaining HERO-mismatch causes — `is_error`, eligibility (kind/lines), parent_clamp — are all permanent at the moment of the toggle and DR-2 correctly clears them.

If both `is_error=True` and `phase=STREAMING` hold (rare but possible — error frame received mid-stream), `_compute_tier`'s `is_error` guard at `layout_resolver.py:259-261` fires first and the resolver returns DEFAULT with `reason="error_override"`. DR-2 then evaluates `inputs.is_error` first (line 215) and takes the error-clear path — the override is cleared, flash is "hero unavailable — block errored". This matches the `is_error=True` row of the behavior table; no separate row is needed.

### Tests (5)

- `test_collect_density_inputs_auto_resolve_defaults` — panel with `_user_collapse_override=True, _user_override_tier=COMPACT`; call `_collect_density_inputs()` (no kwargs); assert returned `inputs.user_override is True` and `inputs.user_override_tier == COMPACT` (the on-file fallback is the central invariant of the helper's auto-resolve path); also assert `user_scrolled_up` reflects live `output_panel._user_scrolled_up`.
- `test_collect_density_inputs_explicit_override_skips_on_file_fallback` — panel with `_user_override_tier=COMPACT`; call `_collect_density_inputs(user_override=True, user_override_tier=HERO)`; assert returned `inputs.user_override_tier == HERO` (explicit wins over on-file).
- `test_collect_density_inputs_requires_explicit_tier_when_override_true` — `_collect_density_inputs(user_override=True)` (no tier) → raises `ValueError`.
- `test_collect_density_inputs_diff_threshold` — panel with `_tool_name` mapped to a diff-primary spec; assert returned `inputs.threshold == 20` (via `_category_default_collapsed_lines`).
- `test_collect_density_inputs_spec_for_failure_falls_back_to_category_default` — patch `spec_for` to raise; assert returned `inputs.threshold == _CATEGORY_DEFAULTS[self._category].default_collapsed_lines` (the swallow path in `_category_default_collapsed_lines`). Exercises the `except Exception: _log.debug(..., exc_info=True)` branch so the swallow is verified, not silently relied upon.

---

## DR-4 — Production-write lint for reactive tier-derived state

### Problem

`_apply_layout` is the canonical writer of `self.density` and `self.collapsed` for `ToolPanel`. Direct writes from elsewhere bypass the axis-bus, density_reason, and flash machinery. Pre-flight grep finds writes at the following locations:

| File:line | Class | Status |
|-----------|-------|--------|
| `_core.py:149`, `_core.py:225` | `ToolPanel` | inside `_core.py` — co-located with `_apply_layout`; covered by file-level allow |
| `_completion.py:377` | `ToolPanel` | acknowledged eager-uncollapse exception (error completion; `_post_complete_tidy` early-returns so the resolver never runs) |
| `_actions.py:900` | `ToolPanel.on_tool_header_clicked` | **real escape** — direct write bypasses resolver / flash / axis-bus on header click |
| `_child.py:71` | `ChildPanel.action_toggle_collapse` (override) | **real escape** — `ChildPanel(ToolPanel)` inherits `collapsed`, override regresses to bool toggle |

Both `_actions.py:900` and `_child.py:71` are real escapes from `_apply_layout`. `ChildPanel` (`_child.py:15`) inherits `ToolPanel` and does **not** redefine `collapsed`; the reactive being written *is* `ToolPanel.collapsed`. The override at `_child.py:70-71` shadows the resolver-aware `_ToolPanelActionsMixin.action_toggle_collapse` it would otherwise inherit, replacing it with a boolean toggle.

### DR-4a — fix `on_tool_header_clicked` before the lint lands

In `_actions.py:898-900`:

```python
def on_tool_header_clicked(self, event: "object") -> None:
    getattr(event, "stop", lambda: None)()
    self.collapsed = not self.collapsed  # type: ignore[attr-defined]
```

Replace with a delegation to `action_toggle_collapse` so click and keybinding share the same code path:

```python
def on_tool_header_clicked(self, event: "object") -> None:
    getattr(event, "stop", lambda: None)()
    self.action_toggle_collapse()
```

This routes the click through resolver → `_on_tier_change` → `_apply_layout`, gaining the axis-bus mirror, density_reason write, and flash machinery for free. Behavior change: the click now cycles DEFAULT→COMPACT→HERO instead of toggling boolean collapsed. This matches what the keybinding does and is the *spec series'* canonical interpretation of "toggle." If reviewer pushes back on the cycle-vs-bool distinction, the alternative is a minimal `LayoutDecision` synthesis at the click site, but the cycle-unification is cleaner and removes a UX inconsistency between mouse and keyboard.

Test (1, added to DR-4): `test_header_click_cycles_through_resolver` — partially-mounted ToolPanel; simulate `on_tool_header_clicked`; assert resolver was called and panel went DEFAULT → COMPACT (or whichever next tier the cycle picks). Asserts the click no longer writes `self.collapsed` directly.

### DR-4b — drop the `ChildPanel.action_toggle_collapse` override

In `_child.py:70-71`:

```python
def action_toggle_collapse(self) -> None:
    self.collapsed = not self.collapsed
```

Delete this override. `ChildPanel` then inherits `_ToolPanelActionsMixin.action_toggle_collapse`, which routes through the resolver. Behavior change: the Enter keybinding on a child panel now cycles DEFAULT → COMPACT → HERO instead of toggling boolean collapsed. This is consistent with DR-4a (header click) and the parent ToolPanel's keybinding.

ChildPanel UX consideration: child panels start with `--compact` CSS class and the `_compact_mode=True` flag, which is a different axis (compact-mode visual treatment, toggled via `alt+c`/`action_toggle_compact`). The `collapsed` reactive controls body visibility independently. Cycling via the resolver does not touch `_compact_mode`. If reviewer wants child panels to skip HERO (e.g. nested HERO is visually noisy), the right fix is a `ChildPanel`-specific cycle override on `_next_tier_in_cycle`, not preserving the bool toggle. Out of scope here unless reviewer flags; spec author's recommendation is to delete the override and observe in dogfood before adding tier-cycle restrictions.

Test (1, added to DR-4): `test_child_panel_toggle_collapse_routes_through_resolver` — construct `ChildPanel`; call `action_toggle_collapse`; assert `_resolver.resolve` was invoked. Pinned so a future reintroduction of the bool-toggle override fails fast.

Note: `ChildPanel.watch_collapsed` (`_child.py:85-90`) is unaffected by DR-4b. It overrides only the body-display toggle and does not duplicate footer logic; the resolver-driven `_apply_layout` already runs for ChildPanel via `_on_tier_change` and writes footer state to ChildPanel's composed `FooterPane` (`_child.py:36-39`). DR-4b changes which actions trigger the resolver path, not what the resolver path does.

### Lint scope

`_user_collapse_override`, `_user_override_tier`, and `_auto_collapsed` are deliberately excluded:

- `_user_collapse_override` and `_user_override_tier` are imperatively written by `action_toggle_collapse` and `action_density_trace` *by design* — they are "user has spoken" memory, not tier mirrors. DR-2 modifies that imperative pattern but does not eliminate it.
- `_auto_collapsed` is written only by `_apply_layout` (line 342) — already compliant; linting it is correct but adds maintenance for no marginal benefit beyond what visual code review already covers. Defer to a follow-up if the maintenance cost stays low.

### Fix

Add a single grep-based test in `tests/tui/test_density_resolver_single_write.py`:

```python
def test_no_production_writes_to_reactive_tier_state_outside_apply_layout():
    """Single-write-path enforcement for reactive tier-derived state.

    Only _core.py (which contains _apply_layout) and _completion.py:377
    (the documented eager-uncollapse exception) may write self.collapsed
    or self.density in the tool_panel package.
    """
    import subprocess
    pattern = r"\bself\.(collapsed|density)\s*=(?!=)"
    result = subprocess.run(
        ["git", "grep", "-nP", pattern, "--", "hermes_cli/tui/tool_panel/"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode in (0, 1), (
        f"git grep failed (returncode={result.returncode}): {result.stderr}"
    )
    ALLOWED = {
        "hermes_cli/tui/tool_panel/_core.py",          # _apply_layout owns these writes
        "hermes_cli/tui/tool_panel/_completion.py",    # set_result_summary eager-uncollapse
    }
    offenders = []
    for line in result.stdout.splitlines():
        path = line.split(":", 1)[0]
        if path not in ALLOWED:
            offenders.append(line)
    assert not offenders, (
        f"production writes to reactive tier state outside _apply_layout:\n"
        + "\n".join(offenders)
        + "\nMove the write into ToolPanel._apply_layout, or document the exception "
          "and update the ALLOWED set with a code-comment cross-reference."
    )
```

Per-line pinning of the allowed exception in `_completion.py` is rejected — line numbers churn. The file-level allow-list with the comment-documented exception inside the file is the right granularity. If a *second* exception ever appears in `_completion.py`, the reviewer's job is to weigh whether to expand `_apply_layout`'s contract to cover it.

### Tests (3)

- `test_no_production_writes_to_reactive_tier_state_outside_apply_layout` — body shown above. Self-contained; no fixture required.
- `test_header_click_cycles_through_resolver` — partially-mounted ToolPanel; call `on_tool_header_clicked` with a stub event; assert `_resolver.resolve` was invoked and the resulting tier matches the cycle's next step from the panel's pre-click tier. Asserts DR-4a's delegation, not just the lint passing.
- `test_child_panel_toggle_collapse_routes_through_resolver` — construct `ChildPanel`; call `action_toggle_collapse`; assert `_resolver.resolve` was invoked and `self.collapsed` was not directly assigned. Asserts DR-4b's override-deletion.

---

## Implementation order

1. **Pre-flight verification** — confirm the surface assumed by this spec exists on the target branch.
2. **DR-1** — pure resolver change, isolated. 3 tests pass before proceeding.
3. **DR-3** — helper introduction. Migrate the three inline sites. The DR-1 + DR-3 behavior interaction (action sites now read live scroll state) is verified by the DR-3 tests and by re-running existing tests in `tests/tui/test_tool_panel*.py`.
4. **DR-2** — divergence-reset. Depends on DR-3 only insofar as both touch the action handlers; DR-2's logic is post-`resolve()` and orthogonal to how inputs were built. Order DR-3 before DR-2 to minimize merge conflicts.
5. **DR-4a** — fix `on_tool_header_clicked` to delegate to `action_toggle_collapse`. Land before the lint so the lint's first run passes.
6. **DR-4b** — drop `ChildPanel.action_toggle_collapse` override so `ChildPanel` inherits the resolver-aware path. Land before the lint.
7. **DR-4** — lint test. Last because the lint will fire on any in-progress unmigrated direct writes; running it last lets DR-1/DR-2/DR-3/DR-4a/DR-4b land cleanly first. If DR-4 finds an offender that's not in the documented allow-list, that's a real escape from `_apply_layout` — investigate before expanding the allow-list.

---

## Out of scope (deferred)

- **`_user_collapse_override` / `_user_override_tier` resolver ownership.** Cleaner architecturally but couples a pure-function resolver to per-panel state and forces resolver unit tests to fabricate panel fixtures. Revisit when a use case justifies the coupling.
- **`output_panel._user_scrolled_up` public API.** `_is_user_scrolled_up()` reaches into a private attribute. Tracked in axis-audit follow-ups; not blocking this spec.
- **Lint expansion to `_user_collapse_override` / `_user_override_tier` / `_auto_collapsed`.** Add when the maintenance cost of a slightly larger allow-list is repaid by a real near-miss bug.
- **`resolve_full()` migration for action handlers.** Would let DR-2 read `result.reason` instead of post-resolve tier comparison. Not load-bearing; defer.
- **Spec1 amendment for "Override beats scroll" wording.** Not filed; the inconsistency is documented in the DR-1 cross-spec note.

---

## Test file layout

```python
# tests/tui/test_density_resolver_single_write.py

class TestScrollOverridePrecedence: ...      # 4 tests (DR-1, pure resolver)
class TestRejectionDivergenceReset: ...      # 6 tests (DR-2, inline-constructed panel)
class TestCollectDensityInputsHelper: ...    # 5 tests (DR-3, inline-constructed panel)

def test_no_production_writes_to_reactive_tier_state_outside_apply_layout(): ...  # DR-4 lint
def test_header_click_cycles_through_resolver(): ...                              # DR-4a click
def test_child_panel_toggle_collapse_routes_through_resolver(): ...               # DR-4b
# Total: 18 tests
```

DR-1 tests use plain `LayoutInputs` instances — no Textual mount. DR-2 / DR-3 tests construct `ToolPanel` directly inline (pattern mirrored from `tests/tui/test_tool_panel.py:590`; this file has no shared `_make_panel` fixture). DR-4 lint test invokes `git grep` via `subprocess.run`; DR-4 click test constructs ToolPanel inline.
