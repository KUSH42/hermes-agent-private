# Tool Panel — Density Resolver Spec (Move 1)

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** consolidationplan.md Move 1 — single DensityResolver per tool block
**Prereq:** Move 3 (axis bus on `ToolCallViewState`) — `density: DensityTier` field must exist on view-state with a default
**Test file:** `tests/tui/test_density_resolver.py`
**Estimated tests:** 40

---

## Summary

Today the auto-collapse decision for a tool block is split across four sites
(`ToolPanel.collapsed` reactive, `_auto_collapsed`, `_user_collapse_override`,
`_apply_complete_auto_collapse`) plus an independent header-tail trim path
(`tool_blocks/_header.py::_DROP_ORDER` / `_trim_tail_segments`). The footer has
no tier behavior at all — it is shown-or-hidden by `not self.collapsed`.

This spec introduces a single `DensityResolver` per tool block. Inputs: phase,
error flag, focus, scroll-up, user override, body line count, viewport row
budget. Output: a single `DensityTier` posted on the view-state. Header tail
trim, footer visibility, and panel collapse class all become consumers of the
resolver's output. The user-visible win: footer can degrade alongside the
header instead of vanishing wholesale, and the auto-collapse rule set becomes
a deterministic function testable in isolation.

This spec does **not** introduce HERO or TRACE tiers — those are deferred per
the consolidation plan. We ship with two tiers (`DEFAULT`, `COMPACT`) that map
1:1 onto today's `collapsed in {False, True}` so existing callers and tests
keep their semantics. The resolver makes adding HERO/TRACE later trivial.

---

## DR-1 — `DensityTier` enum and `DensityResolver` class

### Problem

Density is decided implicitly by `_apply_complete_auto_collapse` writing to a
reactive bool. There is no enum, no module, no testable boundary. Every fix
("don't auto-collapse on focus", "force expand on error", "respect user
override") is patched ad-hoc into one function.

### Fix

New module `hermes_cli/tui/tool_panel/density.py`:

```python
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from hermes_cli.tui.services.tools import ToolCallState


class DensityTier(str, Enum):
    """Tiers in increasing visual budget. COMPACT = collapsed; DEFAULT = expanded."""
    COMPACT = "compact"
    DEFAULT = "default"
    # HERO and TRACE intentionally omitted; add in follow-up.


@dataclass(frozen=True)
class DensityInputs:
    phase: ToolCallState
    is_error: bool
    has_focus: bool
    user_scrolled_up: bool
    user_override: bool       # True if user manually toggled collapse
    user_override_tier: DensityTier | None  # the tier they last picked
    body_line_count: int
    threshold: int            # category default_collapsed_lines (possibly diff-overridden)
    row_budget: int | None    # viewport row clamp; None = unbounded


class DensityResolver:
    """Single owner of the density decision for one tool block.

    Pure logic: no Textual references, no widget mutation. Caller wires
    inputs in, reads `tier`, applies it.
    """

    def __init__(self) -> None:
        self._tier: DensityTier = DensityTier.DEFAULT
        self._listeners: list[Callable[[DensityTier], None]] = []

    @property
    def tier(self) -> DensityTier:
        return self._tier

    def subscribe(self, fn: Callable[[DensityTier], None]) -> None:
        self._listeners.append(fn)

    def resolve(self, inputs: DensityInputs) -> DensityTier:
        new_tier = self._compute(inputs)
        if new_tier != self._tier:
            self._tier = new_tier
            for fn in self._listeners:
                fn(new_tier)
        return new_tier

    @staticmethod
    def _compute(inp: DensityInputs) -> DensityTier:
        # Modal overrides first — these win regardless of body size.
        if inp.is_error:
            return DensityTier.DEFAULT  # errors must remain readable
        if inp.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
            return DensityTier.DEFAULT  # never compact while running
        if inp.has_focus:
            return DensityTier.DEFAULT  # focused block stays expanded
        if inp.user_override and inp.user_override_tier is not None:
            return inp.user_override_tier
        if inp.user_scrolled_up:
            # Match today's behavior: don't yank content out from under the user.
            return DensityTier.DEFAULT
        # Auto-collapse rule: post-completion + body exceeds category threshold.
        if inp.phase in (ToolCallState.COMPLETING, ToolCallState.DONE):
            if inp.body_line_count > inp.threshold:
                return DensityTier.COMPACT
        return DensityTier.DEFAULT
```

### Behavior table

| phase        | is_error | has_focus | scrolled_up | override (tier) | lines / thr | tier    |
|--------------|----------|-----------|-------------|-----------------|-------------|---------|
| STREAMING    | *        | *         | *           | *               | *           | DEFAULT |
| STARTED      | *        | *         | *           | *               | *           | DEFAULT |
| DONE         | True     | *         | *           | *               | *           | DEFAULT |
| DONE         | False    | True      | *           | *               | *           | DEFAULT |
| DONE         | False    | False     | True        | *               | *           | DEFAULT |
| DONE         | False    | False     | False       | yes (COMPACT)   | *           | COMPACT |
| DONE         | False    | False     | False       | yes (DEFAULT)   | *           | DEFAULT |
| DONE         | False    | False     | False       | no              | 30 / 20     | COMPACT |
| DONE         | False    | False     | False       | no              | 12 / 20     | DEFAULT |
| COMPLETING   | False    | False     | False       | no              | 30 / 20     | COMPACT |
| GENERATED    | *        | *         | *           | *               | *           | DEFAULT |
| CANCELLED    | *        | *         | *           | *               | *           | DEFAULT |
| REMOVED      | *        | *         | *           | *               | *           | DEFAULT |

`row_budget` field on `DensityInputs` is reserved but not read by `_compute`
in this spec — pass `None`. A test (`test_row_budget_is_ignored`) verifies that
changing `row_budget` from `None` to any int does not change the returned tier.
Remove the field in a follow-up only if viewport clamping is definitively
abandoned; leave it for now so the call site is stable when HERO lands.

### Tests (15)

- `test_streaming_phase_forces_default` — phase=STREAMING ignores body size
- `test_started_phase_forces_default`
- `test_generated_phase_forces_default` — GENERATED falls through to DEFAULT
- `test_cancelled_phase_forces_default`
- `test_error_forces_default_even_with_user_compact_override` — is_error wins
- `test_focus_forces_default`
- `test_scrolled_up_forces_default`
- `test_user_override_compact_respected` — override_tier=COMPACT, no modal
- `test_user_override_default_respected` — override_tier=DEFAULT, body > threshold
- `test_done_over_threshold_collapses_to_compact`
- `test_done_under_threshold_stays_default`
- `test_completing_over_threshold_collapses_to_compact`
- `test_listener_fires_on_tier_change` — subscribe + resolve to different tier
- `test_listener_does_not_fire_when_tier_unchanged`
- `test_row_budget_is_ignored` — same tier with row_budget=None vs row_budget=5

---

## DR-2 — `ToolPanel` consumes resolver instead of reactive bool

### Problem

`hermes_cli/tui/tool_panel/_completion.py:282-322` (`_apply_complete_auto_collapse`)
writes `self.collapsed = should_collapse` and `self._auto_collapsed = should_collapse`
inline. The same function bails on `_user_collapse_override`, on focus, on
scrolled-up — each as an early `return`, with the focus/scrolled-up paths setting
`self._should_auto_collapse = True` to defer the collapse until conditions clear.
`_actions.py:25-29` toggles `collapsed` and flips `_user_collapse_override`.
`_post_complete_tidy` (line 444) re-runs the same logic.

This is the resolver's job. The panel keeps the reactive (CSS hooks watch it)
but does not decide its value.

### Fix

In `tool_panel/_core.py`:

```python
# new import + instance attr
from hermes_cli.tui.tool_panel.density import DensityResolver, DensityTier

class ToolPanel(Widget):
    collapsed: reactive[bool] = reactive(False, layout=False)
    # NEW
    density: reactive[DensityTier] = reactive(DensityTier.DEFAULT, layout=False)

    def __init__(self, ...):
        ...
        self._resolver = DensityResolver()
        self._resolver.subscribe(self._on_tier_change)
        self._user_override_tier: DensityTier | None = None
        # _user_collapse_override stays — it now means "user has spoken"
        # _should_auto_collapse stays — resolver re-fires via on_focus_changed
        # when a previously-deferred collapse condition clears (see DR-2 note below)

    def _on_tier_change(self, tier: DensityTier) -> None:
        self.density = tier
        self.collapsed = (tier == DensityTier.COMPACT)
        self._auto_collapsed = (tier == DensityTier.COMPACT) and not self._user_collapse_override
```

**Deferred-collapse preservation** — today when `has_focus=True` at completion,
`_apply_complete_auto_collapse` returns early with `_should_auto_collapse = True`.
Later, `on_blur` / `on_focus_changed` calls `_apply_complete_auto_collapse` to
fire the deferred collapse. This spec preserves that flow: `_should_auto_collapse`
stays on ToolPanel; `on_focus_changed` still calls `_apply_complete_auto_collapse`
after checking it. The resolver simply receives updated `has_focus=False` inputs
at that second call and returns COMPACT if other conditions allow.

In `tool_panel/_completion.py`, replace `_apply_complete_auto_collapse` body:

```python
def _apply_complete_auto_collapse(self) -> None:
    from hermes_cli.tui.tool_category import _CATEGORY_DEFAULTS, spec_for as _spec_for
    from hermes_cli.tui.tool_panel.density import DensityInputs

    # Only run after completion; no-op during live streaming.
    if self._result_summary_v4 is None:
        return

    threshold = _CATEGORY_DEFAULTS[self._category].default_collapsed_lines
    try:
        spec = _spec_for(self._tool_name or "")
        if spec.primary_result == "diff":
            threshold = 20
    except Exception:
        _log.debug("spec_for failed for %r", self._tool_name, exc_info=True)

    user_scrolled_up = False
    try:
        output = self.app.query_one("#output-panel")
        if getattr(output, "_user_scrolled_up", False):
            user_scrolled_up = True
    except NoMatches:
        pass

    has_focus = self.has_focus or bool(list(self.query("*:focus")))
    if has_focus:
        self._should_auto_collapse = True  # defer until focus clears
        return

    inputs = DensityInputs(
        phase=self._view_state.state if self._view_state else ToolCallState.DONE,
        is_error=bool(self._result_summary_v4.is_error),
        has_focus=False,  # focus check done above; False here is accurate
        user_scrolled_up=user_scrolled_up,
        user_override=self._user_collapse_override,
        user_override_tier=self._user_override_tier,
        body_line_count=self._body_line_count(),
        threshold=threshold,
        row_budget=None,  # viewport clamp deferred to follow-up
    )
    prev_tier = self._resolver.tier
    self._resolver.resolve(inputs)

    # Flash only on auto-collapse transitions, not on user-driven resolves.
    if (not self._user_collapse_override
            and self._resolver.tier == DensityTier.COMPACT
            and prev_tier != DensityTier.COMPACT):
        line_count = self._body_line_count()
        if self._saved_visible_start is None and self._block is not None:
            visible_cap = int(getattr(self._block, "_visible_cap", 200) or 200)
            self._saved_visible_start = max(0, line_count - visible_cap)
        self._flash_header(f"▾ auto-collapsed ({line_count} lines)", tone="success")
```

In `tool_panel/_actions.py:25-29` (toggle action) — toggle sets the override
flag and tier, then calls the resolver directly (not `_apply_complete_auto_collapse`,
which guards on `_result_summary_v4 is None` and would also fire a flash):

```python
def action_toggle_collapse(self) -> None:
    new_tier = (DensityTier.DEFAULT
                if self._resolver.tier == DensityTier.COMPACT
                else DensityTier.COMPACT)
    self._user_collapse_override = True
    self._user_override_tier = new_tier
    self._auto_collapsed = False
    # Build minimal inputs for a user-driven toggle; no flash path.
    from hermes_cli.tui.tool_panel.density import DensityInputs
    inputs = DensityInputs(
        phase=self._view_state.state if self._view_state else ToolCallState.DONE,
        is_error=bool(
            getattr(self._result_summary_v4, "is_error", False)
            if self._result_summary_v4 else False
        ),
        has_focus=False,
        user_scrolled_up=False,
        user_override=True,
        user_override_tier=new_tier,
        body_line_count=self._body_line_count(),
        threshold=0,  # irrelevant; override wins
        row_budget=None,
    )
    self._resolver.resolve(inputs)
```

`_post_complete_tidy` calls `_apply_complete_auto_collapse()` unchanged — the
guard at the top (`_result_summary_v4 is None → return`) makes it safe.

### Tests (14)

- `test_panel_collapsed_reflects_resolver_compact` — resolver → COMPACT, panel.collapsed True
- `test_panel_collapsed_reflects_resolver_default` — resolver → DEFAULT, panel.collapsed False
- `test_panel_density_reactive_updates_on_resolve`
- `test_auto_collapse_noop_before_result_summary` — `_result_summary_v4 is None` returns early
- `test_user_toggle_sets_override_and_tier` — action_toggle_collapse, no flash fired
- `test_user_toggle_compact_then_resolve_keeps_compact` — override sticks across re-resolve
- `test_user_toggle_default_overrides_auto_collapse` — body > threshold, user picked DEFAULT
- `test_focus_defers_collapse_sets_should_auto_collapse` — has_focus True returns early, flag set
- `test_deferred_collapse_fires_when_focus_clears` — second call with has_focus=False collapses
- `test_scrolled_up_skips_collapse`
- `test_error_panel_never_collapses` — is_error sets DEFAULT
- `test_diff_threshold_uses_20_lines`
- `test_flash_fires_only_on_auto_compact_transition` — no flash on user toggle; flash on auto
- `test_flash_does_not_fire_on_second_auto_resolve` — tier already COMPACT, no re-flash

---

## DR-3 — Footer tier-aware visibility

### Problem

`tool_panel/_completion.py:457`:

```python
show = self._has_footer_content() and not self.collapsed
self._footer_pane.styles.display = "block" if show else "none"
```

Footer is binary — shown when expanded, hidden when collapsed. The concept
calls for footer to degrade tier-aware so high-signal chips survive into
COMPACT.

### Fix

Add `set_density(tier)` on `FooterPane` (`tool_panel/_footer.py`). With only
two tiers in this spec, the contract is:

- `DEFAULT` — full footer (current behavior; remediation row + chip ladder)
- `COMPACT` — footer hidden entirely (matches today's `not self.collapsed`)

The plumbing is the win, not the COMPACT rendering. HERO/TRACE follow-up adds
"chips only" / "remediation only" intermediate forms. Lock the contract now so
the follow-up does not re-touch every call site.

```python
# tool_panel/_footer.py
class FooterPane(Widget):
    def set_density(self, tier: DensityTier) -> None:
        self._density = tier
        self._refresh_visibility()

    def _refresh_visibility(self) -> None:
        if self._density == DensityTier.COMPACT:
            self.styles.display = "none"
            return
        # DEFAULT — existing has-content check (use whatever predicate FooterPane
        # currently exposes; confirm method name during implementation — the panel
        # calls _has_footer_content() on itself; FooterPane may expose a different
        # name or implement the check inline).
        self.styles.display = "block" if self._has_footer_content() else "none"
```

In `ToolPanel._on_tier_change`, route to footer:

```python
def _on_tier_change(self, tier: DensityTier) -> None:
    self.density = tier
    self.collapsed = (tier == DensityTier.COMPACT)
    self._auto_collapsed = ...
    if self._footer_pane is not None:
        self._footer_pane.set_density(tier)
```

Replace the manual `show = ... and not self.collapsed` block at
`_completion.py:456-458` with `self._footer_pane._refresh_visibility()`.

### Tests (5)

- `test_footer_hidden_when_tier_compact`
- `test_footer_shown_when_tier_default_and_has_content`
- `test_footer_hidden_when_tier_default_and_no_content`
- `test_set_density_compact_then_default_restores_visibility`
- `test_panel_tier_change_routes_to_footer` — assert FooterPane.set_density called

---

## DR-4 — Header tail-trim reads tier from resolver

### Problem

`hermes_cli/tui/tool_blocks/_header.py:34-87` defines `_DROP_ORDER` and
`_trim_tail_segments(tail_segments, tail_budget) -> list[Segment]` which
decides which trailing segments to drop based on a width budget. The width
budget comes from header layout math; tier is not consulted. After the
resolver lands, tier-aware decisions can be centralised here.

This section does **not** suppress tail in COMPACT mode. R10 (IMPLEMENTED)
deliberately shows exit code chip + duration in the collapsed header — that is
the entire value of the collapsed view. Tail suppression in COMPACT would undo
what R10 shipped. The only change DR-4 makes in this spec is to pass tier
through so future tiers (HERO, TRACE) can be handled without touching every
call site.

### Fix

`_trim_tail_segments` keeps its current signature. Add a thin tier-aware wrapper
that is a no-op for the two tiers this spec introduces (both fall through to
width-budget trimming only), but establishes the call site for future tiers:

```python
# tool_blocks/_header.py
from hermes_cli.tui.tool_panel.density import DensityTier

def trim_tail_for_tier(
    tail_segments: list[Segment],
    tail_budget: int,
    tier: DensityTier,
) -> list[Segment]:
    # COMPACT and DEFAULT both use width-budget trimming only in this spec.
    # HERO / TRACE extensions: add tier-specific segment caps here.
    return _trim_tail_segments(tail_segments, tail_budget)
```

In the header `render()` (around line 394) replace:

```python
tail_segments = _trim_tail_segments(tail_segments, tail_budget)
```

with:

```python
tier = getattr(self._panel, "density", DensityTier.DEFAULT) if self._panel else DensityTier.DEFAULT
tail_segments = trim_tail_for_tier(tail_segments, tail_budget, tier)
```

`_panel` is the existing back-reference the header holds to its owning panel
(verify attribute name during implementation — use `getattr` with default so
header without a panel reference is safe). `_DROP_ORDER` stays the priority
list; `_trim_tail_segments` still owns the per-segment decision.

No behavior change in this spec — the value is the call-site plumbing for
HERO/TRACE follow-up.

### Tests (3)

- `test_trim_tail_for_tier_default_delegates_to_trim_tail_segments` — same output as direct call
- `test_trim_tail_for_tier_compact_delegates_to_trim_tail_segments` — COMPACT: same output as direct call (no suppression)
- `test_trim_tail_for_tier_no_panel_ref_defaults_to_default` — getattr fallback returns DEFAULT tier

---

## DR-5 — Mirror density to `ToolCallViewState`

### Problem

Move 3 added `density: DensityTier` to `ToolCallViewState` with a default
write site TBD. This spec is that write site. Without it, `ToolCallViewState`
always reports `DEFAULT` regardless of what the resolver decided, making it
useless as a bus for cross-subsystem consumers (the renderer registry, plan
panel, etc.).

### Fix

`ToolPanel` needs a `_view_state: ToolCallViewState | None` attribute so
`_on_tier_change` can mirror to it. `ToolRenderingService` already owns each
panel reference; it must wire `_view_state` after mounting the panel. The exact
setter depends on the attach path — either:

- Add a `ToolPanel.attach_view_state(vs: ToolCallViewState) -> None` method and
  call it from `ToolRenderingService` after `block.panel` is resolved, **or**
- Set `panel._view_state = vs` directly if no `attach_panel` hook exists yet.

Implementer: confirm which pattern is in use and pick the one that matches the
existing service/panel coupling style. Either way, `_view_state` starts as
`None` and is set before the first `resolve()` call (which happens at
completion, well after mount).

Extend `_on_tier_change` (introduced in DR-2):

```python
# tool_panel/_core.py — full _on_tier_change after DR-2 + DR-3 + DR-5
def _on_tier_change(self, tier: DensityTier) -> None:
    self.density = tier
    self.collapsed = (tier == DensityTier.COMPACT)
    self._auto_collapsed = (tier == DensityTier.COMPACT) and not self._user_collapse_override
    if self._footer_pane is not None:
        self._footer_pane.set_density(tier)
    # Mirror to view-state for cross-subsystem readers (renderer registry, etc.)
    if self._view_state is not None:
        self._view_state.density = tier
```

If view-state is not yet wired (race during early lifecycle), skip silently —
resolver state is the source of truth; the mirror is for readers only.

### Tests (3)

- `test_tier_change_mirrors_to_view_state` — stub `_view_state`, assert `.density` updated
- `test_tier_change_no_view_state_no_crash` — `_view_state=None`, no AttributeError
- `test_view_state_not_updated_when_tier_unchanged` — resolver returns same tier, `.density` write not called

---

## Implementation order

1. **DR-1** first — pure module, no Textual. Lands with 15 unit tests; proves
   the resolver logic before any wiring.
2. **DR-2** second — wires resolver into ToolPanel. Largest behavior surface;
   introduces `_on_tier_change` which DR-3 and DR-5 extend.
3. **DR-3** third — footer `set_density`, routed from `_on_tier_change` (DR-2).
4. **DR-5** fourth — extend `_on_tier_change` with view-state mirror. DR-2 must
   exist first because DR-5 code lives inside that method.
5. **DR-4** last — header call-site plumbing. Reads `panel.density` introduced
   in DR-2; independent of DR-3/DR-5.

---

## Out of scope (deferred)

- HERO and TRACE tiers — concept lists them; add after Move 2 lands so the
  registry can react.
- Viewport row-budget clamp — `DensityInputs.row_budget` is reserved but
  unused; resolver currently treats `None` as "no clamp". Wire viewport
  measurement in a follow-up once HERO needs it.
- Parent-child density coupling for nested tool blocks — separate spec.
- Skin/grammar reshaping of tier output — orthogonal, do not mix.

---

## Test file layout

```python
# tests/tui/test_density_resolver.py

class TestDR1Resolver: ...        # 15 tests — pure logic (no Textual)
class TestDR2PanelIntegration: ...# 14 tests — ToolPanel wiring
class TestDR3FooterTier: ...      #  5 tests — FooterPane.set_density
class TestDR4HeaderTrim: ...      #  3 tests — trim_tail_for_tier call-site
class TestDR5ViewStateMirror: ... #  3 tests — view-state mirror
# Total: 40 tests
```

Resolver tests use plain `DensityInputs` instances — no Textual app needed.
Panel/footer tests mount via `app.run_test()` only where reactive-watcher
behavior matters; otherwise targeted construction with `_FakeBlock` /
`SimpleNamespace` view-state.
