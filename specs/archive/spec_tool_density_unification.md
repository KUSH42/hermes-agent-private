# Tool Call — Density Unification Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit H7, M8, M7 (two independent density resolvers; non-atomic write; `t` binding collision)
**Test file:** `tests/tui/test_density_unification.py`
**Estimated tests:** ~35

---

## Summary

The system has **two independent collapse/expansion decisions** with no
coordination:

1. `DensityResolver` (`tool_panel/density.py`) — chooses tier based on body
   lines, phase, error, focus, scroll, kind, threshold, parent clamp.
2. `_DROP_ORDER_BY_TIER` + `trim_tail_for_tier` + `_trim_tail_segments`
   (`tool_blocks/_header.py:58–139`) — chooses which header tail chips to
   drop based on width budget; per-tier ordering selected by current density
   tier.

They share the same row budget but make decisions independently.
concept.md§2 explicitly names this gap. A header drops chips while the body
expands; or the footer hides while the header keeps a verbose tail. Result:
visual inconsistency, no row-budget negotiation.

Plus: `tool_panel/_core.py:259–278` (`_on_tier_change`) writes
`self.density` (Reactive) before `set_axis(vs, "density", tier)`. The
existing comment calls this "intentional" because the resolver was the
source of truth and view-state was a mirror. Under this spec, view-state
becomes the source of truth (DU-2), so the order is inverted and made
indivisible from the perspective of any external observer.

This spec introduces a **single resolver** that owns row-budget negotiation
across header-tail, body-tier, and footer-visibility, with atomic
view-state-first write on tier change.

It also folds in a small prerequisite for downstream specs (Lifecycle
Legibility LL-4): the `t` binding currently collides between ToolPanel
(kind override, line 86) and ToolsOverlay (tree/timeline toggle, line 313),
and ToolPanel `T` is already bound to `density_trace` (line 84). DU-6
resolves both collisions so `Shift+T` is free for LL-4's kind-revert action
without any inter-spec ordering games.

---

## DU-1 — Single LayoutResolver replaces two parallel resolvers

### Problem

`tool_panel/density.py:58–135` (`DensityResolver`) decides body tier.
`tool_blocks/_header.py:58–139` (`_DROP_ORDER_DEFAULT|HERO|COMPACT`,
`_DROP_ORDER_BY_TIER`, `trim_tail_for_tier`, `_trim_tail_segments`) decides
header tail drop-order. Both consume similar inputs (width, phase, focus,
tier) but neither sees the other's decision.

### Fix

New module `hermes_cli/tui/tool_panel/layout_resolver.py`. Move
`DensityTier` enum into this module (re-exported from `density.py` until
DU-3).

```python
@dataclass(frozen=True)
class LayoutDecision:
    tier: DensityTier
    footer_visible: bool
    width: int                      # echoed for renderer consumption (DU-5)
    reason: Literal["auto", "user", "error_override", "initial", "parent_clamp"]

class ToolBlockLayoutResolver:  # full name to avoid scope confusion with PaneManager
    def resolve(self, inputs: LayoutInputs) -> LayoutDecision: ...

    # Header tail trimming is exposed as a separate method because tail
    # segments are built incrementally inside the header render pass
    # (see _header.py:498–507 — exit chip, remediation, duration are
    # appended just before the trim call). The resolver owns the per-tier
    # drop-order constants (moved here in DU-1 from _header.py); the
    # header calls this with already-built segments.
    def trim_header_tail(
        self,
        segments: list[tuple[str, "Text"]],
        budget: int,
        tier: DensityTier,
    ) -> list[tuple[str, "Text"]]: ...
```

`LayoutInputs` is the union of current `DensityInputs` (density.py:40–55)
and the inputs `_trim_tail_segments` reads:

```python
@dataclass(frozen=True)
class LayoutInputs:
    width: int
    phase: ToolCallState
    is_error: bool
    is_focused: bool
    user_scrolled_up: bool
    body_line_count: int
    threshold: int                  # from category default_collapsed_lines
    kind: ResultKind | None         # required for HERO eligibility
    parent_clamp: DensityTier | None
    user_tier_override: DensityTier | None
    user_collapsed: bool
    has_footer_content: bool
```

`tail_segments` are *not* in `LayoutInputs` — they're built inside the
header render pass and trimmed by `resolver.trim_header_tail(...)` after
the resolver has produced a `LayoutDecision`. This preserves the existing
header-render call graph; only the per-tier drop-order constants relocate.

Resolver runs in 3 stages, in order:

1. **Tier selection** — port existing `DensityResolver.resolve` body
   verbatim (HERO auto-clause requires `kind in {DIFF, JSON, TABLE}` AND
   `phase in {COMPLETING, DONE}` AND `body_line_count <= 8` AND not
   `is_error`/streaming/focused/scrolled/overridden); apply `parent_clamp`
   exemption for errors.
2. **Footer visibility** — deterministic:
   `tier != COMPACT and not user_collapsed and has_footer_content`.
3. **Header drop method** — `trim_header_tail` is exposed as a method on
   the resolver. The per-tier drop-order constants
   (`_DROP_ORDER_DEFAULT|HERO|COMPACT`, `_DROP_ORDER_BY_TIER`) and the
   trimming primitive (`_trim_tail_segments`) are *copied* into
   `layout_resolver.py` in DU-1; the originals in `_header.py` remain in
   place during DU-1/2/4/5 and are deleted in DU-3.

In DU-1, `DensityResolver` in `density.py` is **untouched** — both
resolvers run side by side. The shim conversion happens in DU-3, after
all production callers have been migrated to `ToolBlockLayoutResolver`.
The DU-3 shim preserves the public surface (`tier` property,
`subscribe(fn)`, `resolve(inputs)`) by aliasing
`DensityResolver = ToolBlockLayoutResolver` (and `DensityInputs =
LayoutInputs`).

### Tests (10)

- `test_resolver_picks_default_tier_on_initial`
- `test_resolver_promotes_to_hero_on_short_diff` (kind=DIFF, phase=DONE,
  body_line_count=4, not focused, not scrolled, no override)
- `test_resolver_demotes_on_scroll_away`
- `test_error_overrides_user_tier`
- `test_user_override_wins_over_auto`
- `test_footer_hidden_in_compact`
- `test_footer_hidden_when_no_content`
- `test_trim_header_tail_drops_match_width_budget` (call
  `resolver.trim_header_tail(segments, budget, tier)`; assert exact
  remaining chip names)
- `test_trim_header_tail_drop_order_matches_tier` (HERO/DEFAULT/COMPACT
  each)
- `test_decision_is_frozen_dataclass`

---

## DU-2 — Atomic view-state-first write of density

### Problem

`tool_panel/_core.py:259–278` (`_on_tier_change`). Today: `self.density =
tier` writes first; `set_axis(vs, "density", tier)` writes second; the
intervening Reactive watcher chain reads `vs.density` and observes the
**old** axis value. The existing comment says this is intentional because
"resolver is the source of truth, not view-state."

This spec inverts that contract: view-state becomes the source of truth.
`set_axis` (services/tools.py:91–105) fires axis watchers
**synchronously** in a `for w in list(view._watchers): w(...)` loop. Any
cross-subsystem reader that goes through `add_axis_watcher` will read
`vs.density == new_tier` immediately. Reactive
(`self.density = decision.tier`) schedules `watch_density` later on
Textual's message pump.

Two consequences a reviewer must understand:

1. While the axis watcher chain is mid-flight, `self.density` still holds
   the old value. Axis watchers must not read `self.density` — they read
   their `view` argument. This is the existing contract (no current axis
   watcher reads ToolPanel reactives) and is documented as a hard rule
   here.
2. By the time `watch_density` fires, `vs.density` has already been
   updated, so Reactive watchers see a consistent
   `self.density == vs.density`.

The "atomic" guarantee is therefore *ordering* (axis-bus first, Reactive
second) not multi-thread exclusion. Textual serializes message-handler
dispatch on the message thread; resolver `notify` paths are all on the
message thread today. DU-2 adds a runtime assert: off-thread callers are
rejected with `RuntimeError`. No mutex is required.

### Fix

Replace `_on_tier_change` body. New helper
`ToolPanel._apply_layout(decision: LayoutDecision)`:

```python
def _apply_layout(self, decision: LayoutDecision) -> None:
    # Hard requirement: message-thread only. Off-thread callers must use
    # call_from_thread to schedule onto the message loop.
    assert _on_message_thread(), "_apply_layout must run on Textual message thread"

    # 1. View-state axis write FIRST — cross-subsystem axis watchers fire here.
    vs = self._view_state or self._lookup_view_state()
    if vs is not None:
        from hermes_cli.tui.services.tools import set_axis
        set_axis(vs, "density", decision.tier)

    # 2. Reactive writes — Textual schedules watcher dispatch on next tick;
    #    by the time watchers read vs.density, step 1 is already visible.
    self.density = decision.tier
    self.collapsed = (decision.tier == DensityTier.COMPACT)
    self._auto_collapsed = (
        decision.tier == DensityTier.COMPACT and not self._user_collapse_override
    )

    # 3. Footer visibility — fold the existing watch_collapsed footer
    #    block (_core.py:227's want_fp branch) into _apply_layout. After
    #    this change, watch_collapsed no longer toggles footer mount/
    #    unmount; only _apply_layout does.
    if self._footer_pane is not None:
        self._footer_pane.set_density(decision.tier)
        self._footer_pane.display = decision.footer_visible

    # 4. Header tier mirror. The header reads tier when it next renders
    #    (it calls resolver.trim_header_tail at render time using
    #    self._panel.density). Set it and refresh.
    header = getattr(self._block, "_header", None)
    if header is not None:
        header._density_tier = decision.tier
        header.refresh()
```

**Scope note**: only the density tier traverses the axis bus. Footer
visibility is ToolPanel-internal display state; header drops are computed
on demand by the header at render time via
`resolver.trim_header_tail(...)`. Neither is added to `AxisName` Literal
nor to `ToolCallViewState`. This keeps the axis-bus contract narrow.

The existing `watch_collapsed` body retains its body-display toggle and
scroll-restore logic (saving `_visible_start`, calling
`rerender_window`). Only the footer mount/unmount branch
(the `want_fp` block, `_core.py:222–229`) is removed; footer visibility
is now solely controlled by `_apply_layout`.

Footer visibility is set via the managed `Widget.display` attribute
(`self._footer_pane.display = bool`). The previous code path used
`fp.styles.display = "block"|"none"`. Standardize on `display = bool`;
remove every direct write to `fp.styles.display` to prevent the two APIs
fighting. Tests must cover the equivalent collapse → footer-hidden
transition through the new path.

### Tests (6)

- `test_view_state_axis_updated_before_reactive` — register one axis
  watcher and one Reactive watcher; both append `(source, vs.density,
  self.density)` to a shared list. Assert the recorded sequence is
  `[("axis", new, old), ("reactive", new, new)]`. The intermediate
  `(axis, new, old)` is acceptable (axis watchers must not read
  `self.density` — documented contract); what is forbidden is any
  observation of `(_, old, new)` or `(reactive, _, old)`.
- `test_reactive_watcher_reads_consistent_density` (Reactive watcher
  reads `vs.density == self.density == new` when it fires)
- `test_apply_layout_idempotent_on_same_decision` (no duplicate axis write
  if tier unchanged)
- `test_apply_layout_off_thread_raises` (assertion fires)
- `test_apply_layout_writes_footer_visibility_and_header_tier` (footer
  pane `display` matches `decision.footer_visible`; header
  `_density_tier` matches `decision.tier`)
- `test_collapse_no_longer_toggles_footer_through_watch_collapsed`
  (regression: setting `self.collapsed = True` directly does not unmount
  footer; only `_apply_layout` does)

---

## DU-3 — Delete old DensityResolver shim and dead drop-order code

### Problem

After DU-1 + DU-2, the shim in `density.py` and the duplicated drop-order
logic in `_header.py` are unused.

### Fix

- Convert `hermes_cli/tui/tool_panel/density.py` to a thin re-export shim:
  re-export `DensityTier`, `DensityInputs` (alias for `LayoutInputs`),
  `DensityResolver` (alias for `ToolBlockLayoutResolver`) from
  `layout_resolver.py`. **Do not delete the module file** — at least 11
  test files import from it (`test_view_state_axis_bus.py`,
  `test_renderer_registry_streaming.py`,
  `test_render_shell_selection_streaming.py`, and others; full list
  enumerated by the AST walker test). Keeping density.py as a re-export
  module avoids a churn migration of every test in this spec.
- Delete from `tool_blocks/_header.py`:
  `_DROP_ORDER_DEFAULT`, `_DROP_ORDER_HERO`, `_DROP_ORDER_COMPACT`,
  `_DROP_ORDER_BY_TIER`, `trim_tail_for_tier`, `_trim_tail_segments`.
  The header now imports the resolver and calls
  `resolver.trim_header_tail(...)` at render time. The resolver instance
  is reachable via `self._panel._resolver` (added in DU-1).
- Header call site at `_header.py:507`
  (`tail_segments = trim_tail_for_tier(...)`) is rewritten to
  `tail_segments = self._panel._resolver.trim_header_tail(tail_segments,
  tail_budget, _tier)`.
- Two additional production call sites of `_trim_tail_segments` must be
  migrated in this same step:
  - `hermes_cli/tui/sub_agent_panel.py:81–82` — replace
    `_trim_tail_segments(segments, budget)` with the resolver method
    via the panel's resolver handle (or a module-level singleton if no
    panel is in scope; see migration note below).
  - `hermes_cli/tui/widgets/message_panel.py:109,122` — same.
  Migration note: where no `ToolPanel` is in scope to reach
  `_panel._resolver`, expose a module-level
  `default_resolver()` factory in `layout_resolver.py` that returns a
  process-wide singleton resolver. The singleton is constructed lazily;
  both callers (`sub_agent_panel._update_badges`,
  `message_panel._update_collapsed_stub`) run on the Textual message
  thread, so no lock is required — same thread-discipline contract as
  `_apply_layout` in DU-2.
- Re-export shims in `_header.py` itself (post-deletion) for the names
  `_trim_tail_segments`, `trim_tail_for_tier`, `_DROP_ORDER_DEFAULT`,
  `_DROP_ORDER_HERO`, `_DROP_ORDER_COMPACT`, `_DROP_ORDER_BY_TIER`. They
  re-export from `layout_resolver.py` so the substantial body of test
  files that import these names from `tool_blocks._header` (e.g.
  `test_r10_header_only.py`, `test_tui_polish.py`,
  `test_tool_pipeline_quick_wins.py`, `test_header_signal_hardening.py`,
  `test_header_tail_trim.py`, `test_density_tier_realization.py`,
  `test_error_recoverability.py`, `test_header_tail_spec_a.py`,
  `test_density_resolver.py`) keep working without churn migration.
  Same shim pattern as `density.py`.
- Update all production-code imports of `DensityResolver` →
  `ToolBlockLayoutResolver`. Tests are unaffected (they continue to
  import from `tool_panel.density`).
- Re-export `DensityTier` from `tool_panel/__init__.py` so the
  short-form import `from hermes_cli.tui.tool_panel import DensityTier`
  also keeps working.

### Tests (3)

- `test_drop_order_originals_replaced_by_reexport_in_header` — AST walk
  over `tool_blocks/_header.py`; assert no `Assign`/`AnnAssign` whose
  target name is in `{"_DROP_ORDER_DEFAULT", "_DROP_ORDER_HERO",
  "_DROP_ORDER_COMPACT", "_DROP_ORDER_BY_TIER"}` (only re-exports via
  `from ... import` are allowed); no `FunctionDef` whose name is in
  `{"trim_tail_for_tier", "_trim_tail_segments"}` — same rule.
- `test_no_production_callers_of_removed_symbols` — AST walk over
  `hermes_cli/` (production code only, tests excluded); assert no
  `Call` whose `func.id`/`func.attr` is in `{"trim_tail_for_tier",
  "_trim_tail_segments"}` and no `Name` reference to the four
  `_DROP_ORDER_*` constants. The walker uses
  `ast.parse` on each `.py` file under `hermes_cli/` and `ast.walk` to
  collect `Call`, `Name`, `Attribute` nodes.
- `test_density_and_header_reexport_legacy_names` — `import` from both
  `hermes_cli.tui.tool_panel.density` and
  `hermes_cli.tui.tool_blocks._header`; assert
  `DensityResolver is ToolBlockLayoutResolver`,
  `DensityInputs is LayoutInputs`, `_trim_tail_segments` callable,
  `trim_tail_for_tier` callable, all four `_DROP_ORDER_*` lists
  populated, `DensityTier` enum members unchanged.

---

## DU-4 — Width-aware tier promotion

### Problem

Current resolver doesn't consider terminal width when promoting to HERO.
A 60-column terminal promoting a 4-line diff to HERO produces a worse
visual result than DEFAULT.

### Fix

Add width gate to HERO promotion in `ToolBlockLayoutResolver`:

```python
HERO_MIN_WIDTH = 100  # cells; default value

if want_hero and inputs.width < min_hero_width and inputs.user_tier_override is None:
    tier = DensityTier.DEFAULT
```

Config key: `display.tool_hero_min_width` (default 100). Stored in
`hermes_cli/config.py` alongside the existing `display.tool_progress` and
`display.skin_overrides` entries (verified — these are the existing
`display.tool_*` flat-namespaced keys; no `display.tools.*` nested
namespace exists today and this spec does not introduce one). The key is
read by `ToolBlockLayoutResolver` once at construction. Runtime config
edits do not take effect until the next ToolPanel construction (i.e.,
the next tool call). Live config-change propagation is out of scope
for this spec.

User override always wins — width gate only blocks auto-promote. Document
this in the spec body and assert in tests.

### Tests (4)

- `test_hero_blocked_below_min_width`
- `test_hero_allowed_at_or_above_min_width`
- `test_user_override_to_hero_wins_below_min_width` (override beats gate)
- `test_hero_min_width_reads_display_tool_hero_min_width_key`

---

## DU-5 — `LayoutDecision` reaches body renderers via constructor

### Problem

Body renderers (`body_renderers/*.py`) today expose `def build_widget(self)`
with **no arguments**; the view payload is wired into the renderer at
construction time (`renderer = SomeRenderer(view, ...)`). They cannot read
the resolved tier or the negotiated width — they re-derive from
`view.density` which (per DU-2) is now an axis mirror that may be a tick
behind a renderer that runs on the same message it was constructed from.

### Fix

`build_widget` signature is **not** changed. The base class signature in
`body_renderers/base.py:35–45` today is
`__init__(self, payload=None, cls_result=None, *, app=None)`. Add one
keyword-only parameter:

- `BodyRenderer.__init__(self, payload=None, cls_result=None, *, app=None,
  decision: LayoutDecision | None = None)` — default `None` keeps every
  existing call site working.
- Verified subclass override list:
  - `JsonRenderer`, `SearchRenderer`, `EmptyStateRenderer` do **not**
    override `__init__` — base-class change covers them, no migration
    needed.
  - `ShellOutputRenderer.__init__(payload, cls_result, **kwargs)` (line
    17 of `shell.py`) and `DiffRenderer.__init__(payload, cls_result,
    *, app=None, **kwargs)` (line 342 of `diff.py`) **do** override
    `__init__`. Both currently call `super().__init__(payload,
    cls_result, app=app)` and silently drop any other kwargs. They
    must be rewritten to forward `decision=kwargs.pop("decision",
    None)` (or accept `decision=None` explicitly and pass it through).
    Otherwise `decision=` is silently lost on these two renderers.
- Base class stores `self._decision = decision` and exposes
  `decision_or_default(*, phase: ToolCallState, density: DensityTier,
  width: int) -> LayoutDecision`. The fallback synthesizer takes
  *explicit* arguments (not a `view`) — call sites that lack a real
  decision must supply `phase`/`density`/`width` from whatever they have
  on hand. This avoids the spec's earlier mistake of assuming renderers
  carry a `view` object.
- Production call sites in `tool_panel/` and `tool_blocks/` pass
  `decision=` when they have one (i.e. when a `LayoutDecision` is
  threaded through from `_apply_layout`). Where no decision is at hand
  yet, callers omit it and the renderer uses the synthesized fallback.

Backward compatibility: every existing renderer call site continues to
work unmodified (the new kwarg is optional). Tests that construct
renderers directly (~20+ across `test_render_*.py`) need no change.
Migration of individual renderers to actually consume `decision` is
out of scope — DU-5 only proves the parameter is plumbed and the
fallback synthesizer behaves correctly.

### Tests (6)

- `test_renderer_base_accepts_decision_kwarg`
- `test_renderer_decision_defaults_to_none_for_legacy_callers`
- `test_decision_or_default_synthesizes_from_explicit_args`
- `test_tool_panel_constructs_renderers_with_decision_when_available`
- `test_shell_and_diff_forward_decision_through_super` (parametrized
  over `ShellOutputRenderer`, `DiffRenderer`; construct with
  `decision=mock_decision`, assert `_decision is mock_decision` —
  catches the silent-drop regression)
- `test_decision_or_default_returns_passed_decision_when_present`

(Note: actual split-view-vs-unified DiffRenderer behavior is out of scope
for this spec; DU-5 only proves `decision` is plumbed and consumable.
Tests assert plumbing, not new diff behavior.)

---

## DU-6 — Resolve `t` and `T` binding collisions (prereq for LL-4)

### Problem

- `tool_panel/_core.py:84`: `T` = `density_trace` ("Trace tier").
- `tool_panel/_core.py:86`: `t` = `cycle_kind` ("Render as").
- `tools_overlay.py:313`: `t` = `toggle_view` (tree/timeline).

Cross-context collision: same `t` does different things. Worse, ToolPanel
`T` is already taken by `density_trace`, so LL-4's planned `Shift+T` for
kind-revert has no free shortcut.

### Fix

Three rebinds:

| File | Old | New | Notes |
|------|-----|-----|-------|
| `tool_panel/_core.py:84` | `T` → `density_trace` | `Alt+T` → `density_trace` | Diagnostic action; `Ctrl+T` is taken by global status_verbose toggle (`services/keys.py:48–49`) — must not collide |
| `tool_panel/_core.py:86` | `t` → `cycle_kind` | unchanged | Kind override is the high-frequency action |
| `tools_overlay.py:313` | `t` → `toggle_view` | `Shift+T` → `toggle_view` | Frees `t` in overlay; cross-context: `t` becomes a no-op in the overlay (accepted trade-off — overlay-only action is rarer) |

After DU-6 lands, ToolPanel `Shift+T` is **unbound**; LL-4 can claim it
for kind-revert without a further rebind.

ToolsOverlay footer banner update:

```
[Enter] jump  [Esc] close  [/] filter  [C] clear  [s] sort  [Shift+T] tree/timeline  [x] export  [r] refresh
```

One-time learning flash on first ToolsOverlay open per session:
`"tree/timeline now [Shift+T]"` (NORMAL priority, 1.5s). Suppression
state lives **in-memory only on the App instance** —
`HermesApp._t_rebind_hint_shown: bool` (default `False`). The hint shows
once per process lifetime then is suppressed; an explicit `Shift+T` press
during the same process also flips the flag to `True` to suppress
follow-up showings. There is no cross-session persistence (no
`session.discoverability` layer exists today and this spec does not
introduce one — the cost of a one-shot per-session reminder is judged
acceptable).

### Behavior table

| Context | `t` | `T` | `Shift+T` | `Alt+T` | `Ctrl+T` |
|---------|-----|-----|-----------|---------|----------|
| ToolPanel | cycle_kind (unchanged) | unbound (was density_trace) | unbound (LL-4 will claim) | density_trace | global status_verbose (unchanged) |
| ToolsOverlay | unbound | unbound | toggle_view | unbound | global status_verbose (unchanged) |
| Other widgets | unchanged | unchanged | unchanged | unchanged | unchanged |

LL-4 binding is **out of scope** for DU-6 — DU-6 only frees `Shift+T`
on ToolPanel; LL-4 is the spec that adds the new action.

`Alt+T` for `density_trace` is intentionally introduced silently — no
discoverability flash. The action is a low-frequency diagnostic; users
who learned `T` will discover the rebind from the keybindings reference
or the action footer when the panel is focused. Accepted trade-off to
keep DU-6 small.

### Tests (6)

- `test_tools_overlay_t_unbound`
- `test_tools_overlay_shift_t_toggles_view`
- `test_tool_panel_t_still_cycles_kind`
- `test_tool_panel_T_unbound_and_alt_t_traces`
- `test_tool_panel_ctrl_t_still_routes_to_global_status_verbose`
  (regression — global keymap unchanged)
- `test_first_open_flashes_rebind_hint_once_per_process`

---

## Implementation order

1. **DU-6** — rebind keys (smallest, isolated; lands first to free
   `Shift+T` for downstream LL-4 spec).
2. **DU-1** — add `ToolBlockLayoutResolver` and **copy** the per-tier
   drop-order constants and `_trim_tail_segments` primitive into
   `layout_resolver.py`. Originals in `_header.py` and the existing
   `DensityResolver` in `density.py` remain in place — both call paths
   are still live; no caller migrations yet.
3. **DU-2** — switch ToolPanel to `_apply_layout` using new resolver
   (view-state-first write order). `density.py:DensityResolver` is now
   only referenced by tests + a temporary alias kept by DU-3.
4. **DU-4** — add width gate inside resolver (resolver-internal only).
5. **DU-5** — pass `decision` to renderers via constructor kwarg.
6. **DU-3** — convert `density.py` to a re-export shim; delete the
   `_DROP_ORDER_*` constants + `trim_tail_for_tier` + `_trim_tail_segments`
   from `_header.py`; rewrite the `_header.py:507` call site to use
   `self._panel._resolver.trim_header_tail(...)`. AST tests gate the
   deletion.

DU-1 and DU-2 must land in the same merge (no resolver-mismatch state).
DU-3 is the point of no return; the AST tests gate the deletion.

---

## Test file layout

```python
# tests/tui/test_density_unification.py

class TestDU1LayoutResolver: ...        # 10 tests
class TestDU2AtomicWrite: ...           # 6 tests
class TestDU3OldCodeDeleted: ...        # 3 tests
class TestDU4WidthGate: ...             # 4 tests
class TestDU5DecisionToRenderers: ...   # 6 tests
class TestDU6BindingRename: ...         # 6 tests
# Total: 35 tests
```

---

## Risk / rollback

DU-1 and DU-2 land together (no resolver-mismatch state). DU-3 is the
"point of no return"; the AST tests in DU-3 gate the deletion. DU-5 is
most likely to break renderer tests because every renderer constructor
gains a kwarg; mitigation is the `decision=None` default and the
synthesized fallback. Run the body-renderer test files
(`test_diff_renderer*.py`, `test_search_renderer*.py`,
`test_json_renderer*.py`, `test_tool_panel*.py`) as targeted suites
between DU-5 and DU-3 merges.

## Skill / memory hygiene

After implementation merges:

- Update `~/.claude/skills/tui-development/SKILL.md` with the resolver
  consolidation, the axis-bus density-only contract, and the
  view-state-first write order.
- Append gotchas to
  `~/.claude/skills/tui-development/reference_textual_impl_gotchas.md`:
  message-thread requirement on `_apply_layout`, atomicity meaning
  (ordering, not threading).
- Add memory entry under
  `~/.claude/projects/.../memory/project_density_unification.md` and link
  from `MEMORY.md`.
