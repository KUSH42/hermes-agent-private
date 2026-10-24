# Renderers — Thread `LayoutDecision` Through `_swap_renderer` Spec (DTH)

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Out-of-scope from `spec_renderers_concept_audit_fixes.md` (RCA-4) — `decision` is currently dropped at both `_swap_renderer` call sites; renderers reconstruct it lazily via `decision_or_default()`. RCA-4 settled the framing as "by design", but the lazy reconstruction silently re-derives state the resolver already computed, and a future renderer that genuinely needs the resolved decision at `build()` time has no path to it. This spec closes the gap.
**Test file:** `tests/tui/test_decision_threading.py`
**Estimated tests:** ~11

---

## Summary

`BodyRenderer.__init__` accepts `decision: LayoutDecision | None = None`,
but neither `_swap_renderer` call site in
`hermes_cli/tui/tool_panel/_completion.py` passes it. Every renderer
that wants the decision today calls `decision_or_default(phase=, density=,
width=, has_footer_content=)` which **synthesises a fresh
`LayoutDecision`** with `reason="initial"` and `clamp_rows=None`,
discarding whatever the resolver computed upstream.

Two problems:

1. `LayoutDecision.reason` is lost. The resolver emits `"compact"`,
   `"footer-content"`, `"hero"`, etc. — useful for tracing; silently
   becomes `"initial"` inside the renderer.
2. `LayoutDecision.clamp_rows` is set to `None`. Resolver-computed
   clamp values do not propagate to the renderer's body construction.
   Today this is masked because `StreamingToolBlock._visible_cap` is
   the authoritative cap path (AUD8-SNP), but any future renderer
   that wants to consult `clamp_rows` (e.g. mid-build truncation
   decision based on a non-cap signal) cannot.

This spec threads the resolved decision through both `_swap_renderer`
sites, replaces `decision_or_default()`'s synthesis path with an
assertion, and adds tests that pin both the threaded value and the
resolver-source `reason`.

---

## DTH-0 — Extend `LayoutDecision.reason` Literal

### Problem

`LayoutDecision.reason` in `layout_resolver.py:314` is typed as
`Literal["auto", "user", "error_override", "initial", "parent_clamp"]`.
The two new synthesis-path labels ("swap-pre-resolve", "bypass-default")
are not in the union, so any construction using them fails mypy/type
checkers and introduces an undocumented extension point.

### Fix

In `layout_resolver.py:314` change the Literal to:

```python
reason: Literal[
    "auto", "user", "error_override", "initial", "parent_clamp",
    "swap-pre-resolve",  # DTH-1: resolver hasn't run yet when _swap_renderer fires
    "bypass-default",    # DTH-2: renderer constructed outside _swap_renderer
]
```

No behaviour change; pure type annotation extension.

### Tests (1)

- `test_layout_decision_accepts_dth_reason_strings` — construct
  `LayoutDecision` with each new reason string; assert no TypeError.

---

## DTH-1 — Resolve `decision` before `_swap_renderer` runs

### Problem

`_swap_renderer` (`_completion.py:285`) does not have a `LayoutDecision`
in scope when it calls `new_renderer_cls(payload, cls_result, app=,
view_state=)` at line 302. The resolved decision is stored as
`self._resolver._last_decision` (set in `layout_resolver.py:386` after
each `resolve()` call). The resolver is the per-block
`ToolBlockLayoutResolver` instance at `self._resolver` (set in
`_core.py:275`). `view_state` is already in scope inside `_swap_renderer`
via the existing lookup at line 300–301.

### Fix

After the existing `view_state` lookup and before the renderer
instantiation at line 302, add:

```python
# DTH-1: thread the resolver-computed decision so renderer.build() can
# read resolver state (reason, clamp_rows) instead of synthesising it.
decision = getattr(getattr(self, "_resolver", None), "_last_decision", None)
if decision is None:
    # Resolver hasn't run yet for this block (pre-resolve race) — synthesise
    # at the call site with reason "swap-pre-resolve" so the source is
    # traceable. This is the ONLY synthesis path post-DTH inside _swap_renderer.
    # DTH-1-synthesis-allowed
    #
    # Inline imports mirror the pattern in _maybe_swap_renderer (lines 421-424).
    # DensityTier is already at the module top of _completion.py (line 9);
    # ToolCallState and LayoutDecision are not — inline import is safe (same
    # circular-import risk profile as in _maybe_swap_renderer).
    from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision
    from hermes_cli.tui.services.tools import ToolCallState
    phase = view_state.state if view_state is not None else ToolCallState.COMPLETING
    density = view_state.density if view_state is not None else DensityTier.DEFAULT
    has_footer = self._has_footer_content()  # method exists on _ToolPanelCompletionMixin:34
    decision = LayoutDecision(
        tier=density, footer_visible=has_footer,
        width=0,  # unknown pre-resolve; matches LayoutInputs.width default
        reason="swap-pre-resolve", clamp_rows=None,
    )
```

Then pass `decision=decision` into both call sites:

- Line 302 (primary):
  ```python
  renderer = new_renderer_cls(payload, cls_result, app=self.app,
                               view_state=view_state, decision=decision)
  ```
- Line 340 (fallback):
  ```python
  fallback = FallbackRenderer(payload, fallback_cls, app=self.app,
                              view_state=view_state, decision=decision)
  ```

### Tests (4)

- `test_swap_threads_resolved_decision` — stub `self._resolver._last_decision`
  to a known `LayoutDecision`; call `_swap_renderer`; assert the new
  renderer instance's `_decision is` that same object (identity).
- `test_swap_synthesises_when_no_decision` — stub `self._resolver._last_decision`
  to `None`; assert the renderer's `_decision.reason == "swap-pre-resolve"`.
- `test_swap_fallback_path_also_threads_decision` — force
  `build_widget` to raise; assert `FallbackRenderer` instance's `_decision`
  equals the same decision object (pre-resolve or real).
- `test_swap_threads_decision_with_clamp_rows` — stub decision with
  `clamp_rows=8`; assert `renderer._decision.clamp_rows == 8`.

---

## DTH-2 — Replace `decision_or_default` synthesis with assertion

### Problem

`BodyRenderer.decision_or_default()` (`base.py:75-94`) synthesises a
fresh `LayoutDecision` when `self._decision is None`. Post-DTH-1, the
swap path always provides one, so a None decision at this point
indicates a renderer was constructed outside the swap chokepoint —
which is a code-path we want to flag, not paper over.

### Fix

Replace the synthesis branch with a `_log.warning` + synthesis (NOT a
hard assert — too brittle for test stubs that construct renderers
directly). Also add `import traceback` to the module-level imports in
`base.py` (currently only `import logging` is there):

```python
# add to base.py module-level imports:
import traceback

def decision_or_default(self, *, phase, density, width,
                        has_footer_content: bool = False) -> "LayoutDecision":
    if self._decision is not None:
        return self._decision
    # DTH-2: post-DTH-1 _swap_renderer always threads decision. Hitting this
    # branch means construction bypassed _swap_renderer (tests, direct mounts,
    # legacy paths). Synthesise with reason="bypass-default" so the source
    # is traceable in logs.
    _log.warning(
        "%s.decision_or_default: bypassed _swap_renderer; synthesising decision. "
        "Caller stack:\n%s",
        type(self).__name__,
        "".join(traceback.format_stack(limit=6)),
        stacklevel=2,
    )
    from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision
    return LayoutDecision(
        tier=density, footer_visible=has_footer_content, width=width,
        reason="bypass-default", clamp_rows=None,
    )
```

Two reasons strings now exist for synthesised decisions:
- `"swap-pre-resolve"` — DTH-1 site, resolver hadn't run yet.
- `"bypass-default"` — DTH-2 site, renderer constructed outside swap.

Both are distinguishable from resolver-emitted reasons (`"compact"`,
`"footer-content"`, `"hero"`, etc.) in logs and traces.

### Tests (3)

- `test_decision_or_default_returns_threaded_when_present`
- `test_decision_or_default_warns_when_bypassed` — caplog; assert WARNING
  with `"bypassed _swap_renderer"` substring.
- `test_decision_or_default_synthesis_reason_is_bypass_default`

---

## DTH-3 — Invariant gate: no synthesis from `_swap_renderer`

### Problem

DTH-1 lands the threading; nothing prevents a future refactor from
re-introducing a `decision_or_default(...)` call inside `_swap_renderer`
that re-synthesises (which would shadow the threaded value via the
`self._decision is not None` short-circuit, but still indicates intent
drift).

### Fix

AST gate `test_swap_renderer_does_not_synthesise_decision` in
`tests/tui/test_invariants.py`:

Parse `tool_panel/_completion.py`, find the `_swap_renderer` method
body, assert it does NOT contain a `LayoutDecision(...)` constructor
call EXCEPT inside the explicit DTH-1 synthesis fallback (identified
by a sentinel comment `# DTH-1-synthesis-allowed` immediately above
the construction).

### Tests (1)

- `test_swap_renderer_does_not_synthesise_decision` (invariant)

---

## DTH-4 — Doc update in `docs/renderers-concept.md`

### Problem

After DTH-1..3, the "Open gap — `decision` not threaded" paragraph
(already rewritten as "by design" by RCA-4) is incorrect again:
`decision` IS threaded.

### Fix

Replace the RCA-4 paragraph with:

> `decision` is threaded through both `_swap_renderer` call sites (DTH-1, 2026-05-19). Renderers receive the resolver-computed `LayoutDecision` at construction and may read it via `self._decision` or the unchanged `decision_or_default()` accessor. When `_swap_renderer` runs before the resolver has produced a decision (rare; pre-mount race), a synthetic decision with `reason="swap-pre-resolve"` is constructed at the call site. Renderers constructed outside `_swap_renderer` (tests, direct mounts) hit `decision_or_default()`'s `"bypass-default"` synthesis path, which now logs a WARNING with stack so the bypassing caller is identifiable.

Also remove the "Open gap" subheading; the gap is closed.

No version bump (still v0.1a per RCA — the threading is implementation,
not a contract change at the author surface).

### Tests (1)

- `test_renderers_concept_doc_describes_threading` — read doc; assert it
  references `"DTH-1"` and `"swap-pre-resolve"`; assert it does NOT
  contain `"Open gap — \`decision\` not threaded"`.

---

## DTH-5 — Pin one renderer's use of threaded `reason` / `clamp_rows`

### Problem

DTH-1..3 land the plumbing but no production renderer yet *reads* the
resolver-emitted `reason` or `clamp_rows`. Without a consumer, a future
refactor could remove the threading without any visible test failure
(beyond the explicit DTH-1 tests, which mock the decision).

### Fix

Wire **one** consumer end-to-end so the threading has a real failure path.

`FallbackRenderer` overrides `build_widget()` directly and passes a
`header` renderable to `BodyFrame`. That `header` is currently either
`None` (high-confidence) or a `build_rule("unclassified · plain text")`.
Extend the `header` construction to append `[decision: <reason>]` (dim)
when `self._decision is not None and self._decision.reason not in
{"initial", "swap-pre-resolve", "bypass-default"}`:

```python
decision_suffix = ""
if (self._decision is not None
        and self._decision.reason not in {"initial", "swap-pre-resolve", "bypass-default"}):
    decision_suffix = f" [decision: {self._decision.reason}]"
header = (
    build_rule(f"unclassified · plain text{decision_suffix}", colors=self.colors)
    if self._should_show_footer() else None
)
```

Note: `FallbackRenderer.build_widget()` does NOT call
`super().build_widget()`; the `_user_forced_caption_renderable()` path
in `base.build_widget()` is not reached from `FallbackRenderer`.
This consumer does not depend on that path.

This is intentionally low-risk: a suffix string on the existing rule
header on a path users rarely see; the test is what exercises it.

### Tests (1)

- `test_fallback_renderer_shows_decision_reason_in_caption` — construct
  `FallbackRenderer` with a decision that has `reason="compact"`;
  call `build_widget()`; inspect `BodyFrame.header`; assert the rule
  title contains `"[decision: compact]"`.

---

## Out of scope

- Other renderers consuming `decision`. DTH-5 wires one; the rest is a
  per-renderer follow-up if a consumer need surfaces.
- Adding new fields to `LayoutDecision`. Today's fields (`tier`,
  `footer_visible`, `width`, `reason`, `clamp_rows`) are sufficient.
- Resolver changes — the resolver already emits `LayoutDecision`; this
  spec is consumer-side plumbing only.
- Making `decision` a required kwarg on `BodyRenderer.__init__`.
  Optional-with-warning is safer for test stubs and future direct-mount
  paths. Promoting to required is a separate spec once `bypass-default`
  log volume drops to zero in CI.

---

## Implementation order

1. **DTH-0** first — extend `LayoutDecision.reason` Literal. Required
   before any construction of a decision with the new reason strings.
2. **DTH-1** — thread decision at both call sites. Small visible-behaviour
   change; renderers can now read non-None decision.
3. **DTH-2** — `decision_or_default()` rewrite with WARNING. Depends
   on DTH-1 (the warning would fire too often pre-DTH-1).
4. **DTH-3** — AST gate. Lands the lock.
5. **DTH-5** — pin a consumer. Independently testable after DTH-1.
6. **DTH-4** — doc edit. Last, after code stable.

---

## Risk

Low. The threading is a no-op for renderers that ignore `decision`
(majority). The DTH-2 WARNING surfaces test stubs that bypass
`_swap_renderer` but does not break them (synthesis fallback still runs).
DTH-5's caption is a Fallback-path-only string; not a hot path.

Dependency on RCA: this spec assumes RCA-4's "by design" framing was
already merged. If RCA hasn't merged yet, sequence RCA-1/2/3/5/6 first;
RCA-4's framing is the one DTH-4 overwrites.
