# Tool Block — Density Tier Realization Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool block axis audit H2
**Test file:** `tests/tui/test_density_tier_realization.py`
**Estimated tests:** 24

---

## Summary

`DensityTier` enum advertises four tiers (HERO / DEFAULT / COMPACT / TRACE) but `DensityResolver._compute` only ever returns DEFAULT or COMPACT. HERO and TRACE are reserved-but-unread; `trim_tail_for_tier` ignores its tier argument; `FooterPane.set_density` treats anything non-COMPACT as "show". Concept doc and test names imply 4-tier behavior; user surface is binary collapse.

This spec picks **option (b)**: wire HERO and TRACE to concrete resolver rules and give renderers a chance to opt out at COMPACT. Pick (a) — drop the tiers — is rejected because the affordance audit (spec3) needs HERO for "block earned full-width treatment". After this spec the cube has 4 tiers all reachable.

No file deletions. No public API renames. Resolver gains two clauses, two consumers gain one branch each.

---

## DT-1 — HERO tier resolution

### Problem

`DensityResolver._compute` (`hermes_cli/tui/tool_panel/density.py:78-96`) never returns HERO. No call site sets it; no consumer reads it. HERO is dead weight.

### Fix

Add a HERO clause to `_compute` *after* the `user_scrolled_up` early-return and *before* the existing auto-collapse rule. Final branch order in `_compute` (sequential, top-to-bottom):

1. `is_error` modal guard → DEFAULT (existing, line 81)
2. `STREAMING/STARTED` modal guard → DEFAULT (existing, line 83)
3. `has_focus` modal guard → DEFAULT (existing, line 85)
4. `user_override` branch (existing, line 87) — DT-4 inserts a HERO eligibility gate immediately above the generic `user_override_tier is not None` return so explicit-HERO requests can be downgraded when ineligible. Override beats scroll: a user explicitly requesting a tier is honored regardless of scroll position.
5. `user_scrolled_up` early-return → DEFAULT (existing, line 90) — protects against yanking content out of view when no override was set.
6. **NEW: HERO auto-clause** (only reached when none of 1–5 fired)
7. Auto-collapse threshold rule (existing) → COMPACT
8. Fallthrough → DEFAULT

The Combined `_compute` body block later in this spec implements exactly this order.

```python
# Inserted in _compute. Reached after modal guards, user-override, and user_scrolled_up;
# placed immediately before the existing auto-collapse threshold rule. See branch order
# above and the Combined _compute body for exact placement.
if inp.phase in (ToolCallState.COMPLETING, ToolCallState.DONE):
    if (
        inp.body_line_count > 0
        and inp.body_line_count <= _HERO_MAX_LINES
        and inp.kind in _HERO_KINDS
    ):
        return DensityTier.HERO
    if inp.body_line_count > inp.threshold:
        return DensityTier.COMPACT
return DensityTier.DEFAULT
```

The redundant `not inp.is_error` check is dropped — the modal guard at line 81 already returns DEFAULT before this point. Placement after `user_scrolled_up` ensures a scrolled user never sees a surprise HERO promotion.

Constants — module-level in `density.py`:

```python
from hermes_cli.tui.tool_payload import ResultKind  # NEW: runtime import (not under TYPE_CHECKING)

_HERO_MAX_LINES = 8
_HERO_KINDS = frozenset({ResultKind.DIFF, ResultKind.JSON, ResultKind.TABLE})
```

`density.py` today imports `ToolCallState` lazily inside `_compute`; `ResultKind` is referenced at module scope by `_HERO_KINDS`, so it must be a top-level runtime import. Adding it does not introduce a circular import: `tool_payload.py` does not import from `tool_panel/density.py`.

`DensityInputs` is a `@dataclass(frozen=True)` (`density.py:37-49`). Add the new field with an explicit default so existing construction sites that don't pass `kind=` still typecheck:

```python
@dataclass(frozen=True)
class DensityInputs:
    ...  # existing fields unchanged
    kind: "ResultKind | None" = None
```

Resolver treats `kind=None` as "no HERO eligibility". `ToolCallViewState.kind` is `ClassificationResult | None` and `ClassificationResult.kind` is `ResultKind`, so the guarded access is:

```python
kind = view.kind.kind if (view is not None and view.kind is not None) else None
```

There is no `_collect_density_inputs` helper today. `DensityInputs(...)` is constructed inline at exactly two call sites; both must pass the new `kind=` kwarg as part of DT-1:

1. **`_actions.py:41-54`** (`action_toggle_collapse`) — append `kind=_vs.kind.kind if (_vs is not None and _vs.kind is not None) else None,` to the kwargs.
2. **`_completion.py:336-346`** (`_ToolPanelCompletionMixin._apply_complete_auto_collapse` defined at `_completion.py:301`, the post-completion auto-collapse trigger) — same kwarg addition. This site is load-bearing for HERO: without it, `kind=None` defaults silently and the HERO clause never fires when the post-completion auto-resolve runs.

No new helper is introduced. No third call site exists today; if a future site adds `DensityInputs(...)`, it must include `kind=` to remain HERO-eligible.

### Behavior table

| body_lines | kind   | is_error | phase      | threshold | tier   |
|------------|--------|----------|------------|-----------|--------|
| 0          | DIFF   | False    | DONE       | 20        | DEFAULT (no body) |
| 4          | DIFF   | False    | DONE       | 20        | HERO   |
| 4          | DIFF   | False    | COMPLETING | 20        | HERO   |
| 4          | TEXT   | False    | DONE       | 20        | DEFAULT |
| 8          | JSON   | False    | DONE       | 20        | HERO (boundary inclusive) |
| 9          | JSON   | False    | DONE       | 20        | DEFAULT (over HERO cap, under threshold) |
| 9          | JSON   | False    | DONE       | 8         | COMPACT (over HERO cap, over threshold) |
| 4          | DIFF   | True     | DONE       | 20        | DEFAULT (errors win at modal guard) |
| 4          | DIFF   | False    | STREAMING  | 20        | DEFAULT |
| 4          | DIFF   | False    | DONE (user_scrolled_up=True) | 20 | DEFAULT (scroll-protection wins; HERO suppressed) |

### Tests (9)

- `test_hero_diff_under_8_lines` — 5-line DIFF + DONE + threshold=20 → HERO
- `test_hero_json_at_8_lines_inclusive` — 8-line JSON + DONE + threshold=20 → HERO (boundary inclusive)
- `test_hero_completing_phase_qualifies` — 4-line DIFF + COMPLETING + threshold=20 → HERO
- `test_hero_text_does_not_qualify` — 4-line TEXT + DONE → DEFAULT
- `test_hero_long_payload_under_threshold_default` — 9-line DIFF + threshold=20 → DEFAULT (over HERO cap, under auto-collapse threshold)
- `test_hero_long_payload_over_threshold_compact` — 9-line DIFF + threshold=8 → COMPACT (over HERO cap, over threshold)
- `test_hero_error_blocks_hero` — is_error=True + DIFF + 4 lines → DEFAULT (modal guard wins)
- `test_hero_streaming_blocks_hero` — phase=STREAMING + DIFF + 4 lines → DEFAULT
- `test_hero_scrolled_up_user_blocked` — user_scrolled_up=True + DIFF + 4 lines + DONE → DEFAULT (HERO clause never reached)

---

## DT-2 — TRACE tier resolution

### Problem

TRACE has no resolver path. Concept implies "user explicitly requested past row budget" but there is no UX to reach it.

**Note on rank ordering:** `density.py:18` declares `HERO < DEFAULT < COMPACT < TRACE` ranks (TRACE=3, the "tightest"). This rank ordering predates the spec and is used internally by tier-comparison helpers; semantically TRACE in this spec is "show everything, no clamp" — *less* clamped than DEFAULT — but the legacy rank=3 is preserved unchanged. Implementers should not reorder ranks.

### Fix

TRACE is reachable only via explicit user override. `action_expand_all_lines` (`_actions.py:579-582`) currently calls `bar._parent_block.rerender_window(0, total)` — body widget mutation, no resolver path. Add a sibling action that mirrors the inline-`DensityInputs` pattern from `action_toggle_collapse` (`_actions.py:21-55`):

```python
def action_density_trace(self) -> None:
    """Force TRACE tier — show everything, no row clamp."""
    from hermes_cli.tui.tool_panel.density import DensityInputs, DensityTier
    from hermes_cli.tui.services.tools import ToolCallState

    self._user_collapse_override = True
    self._user_override_tier = DensityTier.TRACE
    self._auto_collapsed = False
    _vs = self._view_state or self._lookup_view_state()
    phase = _vs.state if _vs is not None else ToolCallState.DONE
    kind = _vs.kind.kind if (_vs is not None and _vs.kind is not None) else None
    inputs = DensityInputs(
        phase=phase,
        is_error=bool(
            getattr(self._result_summary_v4, "is_error", False)
            if self._result_summary_v4 else False
        ),
        has_focus=False,
        user_scrolled_up=False,
        user_override=True,
        user_override_tier=DensityTier.TRACE,
        body_line_count=self._body_line_count(),
        threshold=0,  # irrelevant; override wins
        row_budget=None,
        kind=kind,
    )
    self._resolver.resolve(inputs)
```

Bind to `T` (uppercase = `shift+t`, a distinct keysym from `*` and `t`). The existing `*` binding for `expand_all_lines` stays untouched — TRACE is a tier override, not a window expansion. Binding row addition at `_core.py:83`:

```python
Binding("*", "expand_all_lines", "Expand all",       show=False),
Binding("T", "density_trace",    "Trace tier",       show=False),
```

**Note on `has_focus=False` in the inputs:** the action hardcodes `has_focus=False` (matching `action_toggle_collapse` at `_actions.py:36-54`). This is intentional — a user pressing `T` on a panel that just received focus must not be silently rejected by the `has_focus` modal guard. The guard reads `inp.has_focus`, which is False here, so the user-driven request is honored even when the panel has DOM focus. The post-completion auto-resolve in `_completion.py:328-331` already early-returns on real focus before constructing `DensityInputs`, so the resolver never sees `has_focus=True` from automatic triggers either.

Rationale for not reusing `*`: Textual `Binding("asterisk", ...)` and `Binding("*", ...)` resolve to the same key (Textual's `_character_to_key('*') == "asterisk"`). Shift+8 cannot be distinguished from `*`; reusing the keysym would silently shadow `expand_all_lines`. Capital `T` (shift+t) sidesteps the collision and reads as "Trace".

`_compute` returns TRACE when `user_override and user_override_tier == TRACE`. **For DT-2 specifically, no additional resolver change is needed beyond what DT-1/DT-4 add.** The existing branch at `density.py:87` (`if inp.user_override and inp.user_override_tier is not None`) already routes TRACE through unchanged.

**Modal-guard interaction:** the existing modal guards at `density.py:81-86` return DEFAULT for `is_error / STREAMING / STARTED / has_focus` *before* the user_override branch. A TRACE request hitting any of these is silently downgraded. `action_density_trace` must inspect the post-resolve tier and flash a context-specific message, then decide whether the override flags persist (for STREAMING the request is *deferred*; for everything else it is *rejected*). Append to the body of `action_density_trace` shown above:

```python
if self._resolver.tier != DensityTier.TRACE:
    if inputs.is_error:
        self._flash_header("trace unavailable — block errored", tone="warning")
        self._user_collapse_override = False
        self._user_override_tier = None
    elif inputs.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
        self._flash_header("trace pending — block still streaming", tone="warning")
        # Flags stay set; the post-completion resolve in _completion.py:336 will
        # promote to TRACE once streaming ends.
    else:
        self._flash_header("trace unavailable", tone="warning")
        self._user_collapse_override = False
        self._user_override_tier = None
```

`FooterPane._refresh_visibility` (`_footer.py:280-285`) currently only reacts to COMPACT (hides) vs everything-else (shows). Add a TRACE branch that forces all artifact rows visible:

```python
def _refresh_visibility(self) -> None:
    from hermes_cli.tui.tool_panel.density import DensityTier
    if self._density == DensityTier.TRACE:
        if not self._show_all_artifacts:
            self._show_all_artifacts = True
            self._rebuild_chips()  # required: chips are not re-rendered automatically when the flag flips
        self.styles.display = "block" if self._has_footer_content() else "none"
        return
    if self._density == DensityTier.COMPACT:
        self.styles.display = "none"
        return
    self.styles.display = "block" if self._has_footer_content() else "none"
```

The `_rebuild_chips()` call (`_footer.py:398-400`, which re-runs `_render_footer(self._last_summary, self._last_promoted)`) mirrors the existing pattern at `_footer.py:508-514` where every `_show_all_artifacts` toggle is followed by a rebuild. Without it, `_rebuild_artifact_buttons` (`_footer.py:402-...`) does not re-execute, so the buttons rendered with `summary.artifacts[:_ARTIFACT_DISPLAY_CAP]` and the `+N more` overflow chip (only emitted when `not self._show_all_artifacts and summary.artifacts_truncated`, `_footer.py:441`) remain on screen unchanged.

Header `_DROP_ORDER` (`tool_blocks/_header.py:57`) ignored under TRACE — keep all segments (no trim). `trim_tail_for_tier` (`tool_blocks/_header.py:84` — public top-level function, no leading underscore) gains:

```python
if tier == DensityTier.TRACE:
    return list(tail_segments)  # no trim
```

### Tests (7)

- `test_trace_via_user_override` — set override + tier=TRACE → resolver returns TRACE
- `test_trace_footer_shows_all_artifacts` — mount `FooterPane` with a `_last_summary` carrying `len(artifacts) > _ARTIFACT_DISPLAY_CAP` and `artifacts_truncated=True` (both required to make the overflow chip render in the COMPACT/DEFAULT baseline). Snapshot the artifact row → confirm the `+N more` overflow chip is present at DEFAULT density. Then `set_density(DensityTier.TRACE)`. Assert: `_show_all_artifacts == True` AND the artifact row contains every entry in `summary.artifacts` (one button per artifact) AND no `--artifact-overflow` chip remains. This proves the TRACE branch fired `_rebuild_chips()` and the rebuild expanded the visible set.
- `test_trace_header_skips_drop_order` — narrow width + TRACE → all segments rendered
- `test_trace_unset_returns_to_default` — clear override → resolver returns DEFAULT
- `test_density_trace_action_binding` — `action_density_trace` callable + flips tier
- `test_trace_during_streaming_flashes_pending` — `phase=STREAMING` + TRACE override → resolver returns DEFAULT, `_flash_header` called with "trace pending"
- `test_trace_on_errored_block_flashes_unavailable` — `is_error=True` + TRACE override → resolver returns DEFAULT, `_flash_header` called with "trace unavailable — block errored"

---

## DT-3 — Renderer opt-out at COMPACT

### Problem

`BodyRenderer.accepts(phase, density)` declared in ABC but every subclass ignores the `density` arg (audit issue L2). Renderers that have a "good compact mode" (e.g. DiffRenderer rendering "+12 -3 in foo.py") have no path to declare "I'm not useful at COMPACT, fall through to summary".

### Fix

Add explicit COMPACT decline to renderers where it makes sense. DiffRenderer, TableRenderer, SearchRenderer return `False` from `accepts(phase, COMPACT)` — Fallback's one-line summary is better at that tier.

```python
# body_renderers/diff.py
@classmethod
def accepts(cls, phase, density):
    if density == DensityTier.COMPACT:
        return False
    return super().accepts(phase, density)
```

Apply identically in `table.py` and `search.py`.

Note: `BodyRenderer.accepts()` (base ABC at `body_renderers/base.py:25`) accepts `(phase, density)` in its signature but only checks `phase` — `density` is unused by the base. The override above performs the COMPACT check itself, then calls `super().accepts(phase, density)` purely to delegate the phase check; the `density` argument flows to the base unused. The base class is *not* expected to grow density-awareness as part of this spec.

`pick_renderer` already walks REGISTRY and respects `accepts()` returning False — no caller change required. FallbackRenderer remains the catch-all for COMPACT.

### Tests (4)

- `test_diff_table_search_decline_compact` — parametrized over `(DiffRenderer, TableRenderer, SearchRenderer)`: each `.accepts(DONE, COMPACT)` is False. One test, three parametrizations covers all three renderers identically (each gets the same fix).
- `test_diff_table_search_accept_default` — parametrized: each renderer's `.accepts(DONE, DEFAULT)` is True.
- `test_pick_renderer_falls_through_for_compact_diff` — `ClassificationResult(kind=DIFF, confidence=0.9)` (confidence > 0.5 to force Rule 3 walk so `accepts()` rejection is the proven cause of fallthrough), `payload.category=ToolCategory.FILE` (any non-SHELL value — SHELL would short-circuit at Rule 1 and never reach the REGISTRY walk), density=COMPACT → `pick_renderer(...) is FallbackRenderer`.
- `test_pick_renderer_diff_at_default` — same payload (`kind=DIFF, confidence=0.9, category=FILE`) at density=DEFAULT → `pick_renderer(...) is DiffRenderer`.

---

## DT-4 — Toggle action cycles three tiers

### Problem

`action_toggle_collapse` (`_actions.py:21-55`) only flips DEFAULT ↔ COMPACT. HERO is unreachable via Enter.

### Fix

Cycle: DEFAULT → COMPACT → HERO → DEFAULT (skip TRACE — that's its own action).

`_next_tier_in_cycle` is a `@staticmethod` on `_ToolPanelActionsMixin` so DT-4 toggle tests can call it without instantiating a `ToolPanel` or mounting a DOM:

```python
@staticmethod
def _next_tier_in_cycle(current: DensityTier) -> DensityTier:
    cycle = (DensityTier.DEFAULT, DensityTier.COMPACT, DensityTier.HERO)
    try:
        idx = cycle.index(current)
    except ValueError:
        # Current tier is TRACE (or any future tier outside the cycle):
        # toggling resets to DEFAULT, leaving the user at a known baseline.
        return DensityTier.DEFAULT
    return cycle[(idx + 1) % len(cycle)]
```

`action_toggle_collapse` calls `self._next_tier_in_cycle(self._resolver.tier)` instead of the existing binary flip. Toggling from TRACE intentionally drops to DEFAULT (via the `ValueError` path); this is the documented exit from TRACE without requiring a separate keybinding.

### Combined `action_toggle_collapse` body (after DT-1 + DT-4)

Both DT-1 (adds `kind=` kwarg) and DT-4 (replaces binary flip + adds flash-on-downgrade) modify `action_toggle_collapse`. The merged final body — drop-in replacement for `_actions.py:21-55`:

```python
def action_toggle_collapse(self) -> None:
    block = getattr(self, "_block", None)
    tail = getattr(block, "_tail", None) if block is not None else None
    if tail is not None and tail.has_class("--visible"):
        tail.remove_class("--visible")
        if hasattr(tail, "dismiss"):
            tail.dismiss()
        return
    from hermes_cli.tui.tool_panel.density import DensityInputs, DensityTier
    from hermes_cli.tui.services.tools import ToolCallState

    requested_tier = self._next_tier_in_cycle(self._resolver.tier)
    self._user_collapse_override = True
    self._user_override_tier = requested_tier
    self._auto_collapsed = False
    _vs = self._view_state or self._lookup_view_state()
    phase = _vs.state if _vs is not None else ToolCallState.DONE
    kind = _vs.kind.kind if (_vs is not None and _vs.kind is not None) else None
    inputs = DensityInputs(
        phase=phase,
        is_error=bool(
            getattr(self._result_summary_v4, "is_error", False)
            if self._result_summary_v4 else False
        ),
        has_focus=False,
        user_scrolled_up=False,
        user_override=True,
        user_override_tier=requested_tier,
        body_line_count=self._body_line_count(),
        threshold=0,  # irrelevant; override wins
        row_budget=None,
        kind=kind,
    )
    self._resolver.resolve(inputs)
    if requested_tier == DensityTier.HERO and self._resolver.tier != DensityTier.HERO:
        self._flash_header("hero unavailable", tone="warning")
```

Header chevron glyph extends:

- DEFAULT → `▾` (current)
- COMPACT → `▸` (current)
- HERO → `★` (new — signals "promoted view")

`_render_v4` (`tool_blocks/_header.py:250`, chevron block at 385-390) gains a HERO branch in chevron resolution. Replace the existing `if self._has_affordances` chevron block with a tier-aware variant. Header reads the resolver tier via the parent ToolPanel — pass it through as `self._density_tier` (set by ToolPanel during render):

```python
if self._has_affordances:
    if self._density_tier == DensityTier.HERO:
        glyph = "  ★"
    elif _safe_collapsed(self):
        glyph = "  ▸"
    else:
        glyph = "  ▾"
    tail_segments.append(("chevron", Text(glyph, style="dim")))
else:
    tail_segments.append(("chevron", Text("  ·", style=f"dim {self._colors().separator_dim}")))
```

`_density_tier` is a new instance attribute on `ToolHeader`. Declare it in `ToolHeader.__init__` (alongside the existing `_has_affordances`, `_line_count`, etc. assignments) as:

```python
self._density_tier: DensityTier = DensityTier.DEFAULT
```

This avoids a class-level shared default (which would alias across instances if ever mutated to a non-immutable value, irrelevant for an Enum but consistent with the surrounding instance-attribute style). The wiring does **not** exist today — `_on_tier_change` (`_core.py:257-268`) currently writes `self.density`, `self.collapsed`, `_auto_collapsed`, calls `_footer_pane.set_density(tier)`, and mirrors to view-state, but never touches the header. DT-4 adds the header write to `_on_tier_change`:

```python
def _on_tier_change(self, tier: DensityTier) -> None:
    """Resolver subscriber — apply tier change to all consumers."""
    self.density = tier
    self.collapsed = (tier == DensityTier.COMPACT)
    self._auto_collapsed = (tier == DensityTier.COMPACT) and not self._user_collapse_override
    if self._footer_pane is not None:
        self._footer_pane.set_density(tier)
    # NEW: header tier mirror so the chevron branch can render HERO ★
    header = getattr(self._block, "_header", None)
    if header is not None:
        header._density_tier = tier
        header.refresh()
    vs = self._view_state or self._lookup_view_state()
    if vs is not None:
        from hermes_cli.tui.services.tools import set_axis
        set_axis(vs, "density", tier)
```

Edge case: HERO requested by user but kind doesn't qualify. The `is_error` modal guard at `density.py:81-82` already returns DEFAULT before any override branch is reached, so `is_error=True` cannot reach the HERO branch — no recheck needed for that case. The remaining ineligibility cases are wrong `kind` and out-of-range `body_line_count`. Fix in two parts:

1. In `_compute`, *before* the generic user_override branch at line 87, gate HERO eligibility:
   ```python
   if inp.user_override and inp.user_override_tier == DensityTier.HERO:
       if (
           inp.kind not in _HERO_KINDS
           or inp.body_line_count == 0
           or inp.body_line_count > _HERO_MAX_LINES
       ):
           return DensityTier.DEFAULT
       return DensityTier.HERO
   ```
   TRACE/COMPACT/DEFAULT continue to fall through the generic override branch unchanged.

2. In `action_toggle_collapse`, capture the requested next tier and compare against `self._resolver.tier` after the resolve call. If they differ and the requested tier was HERO, call `self._flash_header("hero unavailable", tone="warning")`. The full merged method body is shown in the "Combined `action_toggle_collapse` body" block above.

Note: `is_error=True` is already handled by the `is_error` modal guard at `density.py:81` — it returns DEFAULT before reaching the HERO eligibility gate. No additional `is_error` check is needed inside the gate.

### Tests (4)

- `test_toggle_default_to_compact` — pure unit: `_ToolPanelActionsMixin._next_tier_in_cycle(DensityTier.DEFAULT) == DensityTier.COMPACT`
- `test_toggle_compact_to_hero` — pure unit: `_next_tier_in_cycle(DensityTier.COMPACT) == DensityTier.HERO`
- `test_toggle_from_trace_returns_default` — pure unit: `_next_tier_in_cycle(DensityTier.TRACE) == DensityTier.DEFAULT` (ValueError exit path)
- `test_toggle_hero_unavailable_flashes` — instance test: instantiate `ToolPanel` *without* mounting (`_block=None`, `_footer_pane=None` — both are the default); patch `_on_tier_change` on the instance to a no-op (or stub the entire `_resolver` to a fake whose `resolve()` returns DEFAULT after the second call) so the unmounted Textual reactive watchers never fire; stub `_flash_header` (capture mock); use a real `DensityResolver`; current tier DEFAULT, view kind=TEXT, body_line_count=4. First `action_toggle_collapse` advances DEFAULT → COMPACT (succeeds; HERO check is not evaluated because `requested_tier == COMPACT`). Second call requests HERO; the DT-4 HERO eligibility gate (kind=TEXT not in `_HERO_KINDS`) returns DEFAULT instead. Assertions after the second call: `_flash_header` mock called with `("hero unavailable", tone="warning")`, and `self._resolver.tier == DensityTier.DEFAULT`. The assertion targets the resolver's stored tier directly because no DOM is mounted in this test, so the resolver→reactive subscriber wiring is irrelevant; tests that need the `density` reactive must mount the panel via `pilot.run_test`.

---

## Combined `DensityResolver._compute` body (after DT-1 + DT-4)

DT-1 adds the HERO auto-clause. DT-4 adds the HERO eligibility gate inside the user_override path. Both target `_compute` in `density.py`. The merged final body — drop-in replacement starting at `density.py:78`:

```python
@staticmethod
def _compute(inp: DensityInputs) -> DensityTier:
    from hermes_cli.tui.services.tools import ToolCallState

    # Modal overrides — these win regardless of body size or override.
    if inp.is_error:
        return DensityTier.DEFAULT
    if inp.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
        return DensityTier.DEFAULT
    if inp.has_focus:
        return DensityTier.DEFAULT

    # User override path — DT-4 inserts a HERO eligibility gate above the generic branch.
    if inp.user_override and inp.user_override_tier == DensityTier.HERO:
        if (
            inp.kind not in _HERO_KINDS
            or inp.body_line_count == 0
            or inp.body_line_count > _HERO_MAX_LINES
        ):
            return DensityTier.DEFAULT
        return DensityTier.HERO
    if inp.user_override and inp.user_override_tier is not None:
        return inp.user_override_tier

    # Scroll protection — never yank content from a user mid-scroll.
    if inp.user_scrolled_up:
        return DensityTier.DEFAULT

    # DT-1 HERO auto-clause — only reached when not error / not streaming / not focused / not overridden / not scrolled.
    if inp.phase in (ToolCallState.COMPLETING, ToolCallState.DONE):
        if (
            inp.body_line_count > 0
            and inp.body_line_count <= _HERO_MAX_LINES
            and inp.kind in _HERO_KINDS
        ):
            return DensityTier.HERO
        if inp.body_line_count > inp.threshold:
            return DensityTier.COMPACT
    return DensityTier.DEFAULT
```

---

## Implementation order

1. **DT-1** first — adds HERO resolver path, no UX consumers yet, low blast radius
2. **DT-3** second — renderer opt-out independent of toggle UX
3. **DT-4** third — exposes HERO via Enter; depends on DT-1
4. **DT-2** last — TRACE override path; depends on resolver respecting override correctly (already true)

---

## Test file layout

```python
# tests/tui/test_density_tier_realization.py

class TestHeroResolution: ...      # 9 tests (DT-1)
class TestTraceResolution: ...     # 7 tests (DT-2)
class TestRendererCompactOptOut: ... # 4 tests (DT-3)
class TestToggleCycle: ...         # 4 tests (DT-4)
# Total: 24 tests
```

Resolver tests are pure (no mounted DOM): construct `DensityInputs(...)` directly, call `DensityResolver._compute(inp)`, assert returned tier. Renderer `accepts()` tests are pure: call the classmethod and assert bool. Toggle tests for DT-4 are split:

- `test_toggle_default_to_compact`, `test_toggle_compact_to_hero` — pure unit tests against `_next_tier_in_cycle(current)` (no `ToolPanel`, no DOM).
- `test_toggle_hero_unavailable_flashes` — uses an in-process `ToolPanel` instance with a stubbed `_flash_header` (capture mock) and a real `DensityResolver`; calls `action_toggle_collapse` directly, asserts `_flash_header` was called with `"hero unavailable"` and `tier == DensityTier.DEFAULT` after the resolve.

No `_FakeResolver` is needed — the real resolver is pure and cheap to instantiate. No mounted DOM; tests construct ToolPanel without `pilot.run_test`.

---

## Amendments (post-IMPLEMENTED)

- **2026-04-26 — spec2 DR-1 narrowing.** spec1 line 35 ("Override beats scroll: a user explicitly requesting a tier is honored regardless of scroll position.") is narrowed by spec2 (`spec2-density-resolver-single-write-path.md`) DR-1 for the COMPACT-override-with-scroll case only. When `user_override_tier == COMPACT` and `user_scrolled_up == True`, the resolver returns DEFAULT (scroll wins) while preserving `reason="user"`. DEFAULT/HERO/TRACE overrides remain unaffected. This appendix preserves spec1's IMPLEMENTED status while flagging the cross-spec divergence so a reader landing on spec1 first finds the forward link.
