# Renderer Registry — Context-Aware Signature (Move 2a) Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** consolidationplan.md Move 2a — registry signature + ABC change + Phase C migration
**Prereqs:**
  - Move 3 (axis bus on `ToolCallViewState`) — `density: DensityTier` and `kind: ClassificationResult | None` fields exist on view-state
  - Move 1 (Density resolver) — `ToolCallViewState.density` is a real, observable value, not a default placeholder
**Test file:** `tests/tui/test_renderer_registry_context.py`
**Estimated tests:** 29

---

## Summary

Today `pick_renderer(cls_result, payload)` is phase-implicit: callers know they
are in `COMPLETING`/`DONE` because of where they live in the code path. The
streaming renderer hierarchy (`StreamingBodyRenderer` and friends) lives in the
same package but is selected through a wholly separate code path. Density does
not enter the picture at all — every renderer renders the same shape regardless
of whether the block is `DEFAULT` or `COMPACT`.

This spec lifts PHASE and DENSITY from implicit caller context into explicit
arguments, but only for Phase C (post-streaming) selection. Streaming renderers
are deliberately untouched here — folding the legacy `StreamingBodyRenderer`
hierarchy into the same registry is Move 2b.

Concretely:

1. `BodyRenderer` gains a classmethod `accepts(phase, density) -> bool` with a
   default that accepts `{COMPLETING, DONE}` at any density.
2. `pick_renderer` gains required keyword-only arguments `phase` and `density`,
   and filters the REGISTRY through `accepts()` before applying the existing
   confidence/category rules.
3. The two existing call sites (`_completion._maybe_swap_renderer`,
   `_actions.force_renderer`) read PHASE and DENSITY from the block's
   `ToolCallViewState` and pass them through.

The behavioural change is that a renderer can declare it does not want to be
picked at `COMPACT`, and the registry will fall through to the next match. No
existing renderer makes use of that yet — the default `accepts()` keeps current
selection identical. This spec is signature-and-plumbing only; renderers
exploiting tier-aware behaviour land in follow-ups.

---

## R-2A-1 — Add `accepts(phase, density)` to `BodyRenderer` ABC

### Problem

`BodyRenderer` exposes only `can_render(cls_result, payload) -> bool`. There is
no way for a renderer to refuse selection based on phase or density, so all
context filtering happens implicitly at the call site (see `_completion.py:242`
which gates by `ResultKind` and `_completion.py:244` which gates by category).
This forces every new context dimension to be re-implemented in every caller.

```python
# hermes_cli/tui/body_renderers/base.py — current
class BodyRenderer(ABC):
    kind: ClassVar["ResultKind"]
    supports_streaming: ClassVar[bool] = False

    @classmethod
    @abstractmethod
    def can_render(cls, cls_result, payload) -> bool: ...
```

### Fix

Add a classmethod `accepts(phase, density) -> bool` with a default body that
accepts `{COMPLETING, DONE}` at any density. Existing renderers inherit the
default and need no changes. `accepts()` is **non-abstract** — overriding is
opt-in.

```python
# hermes_cli/tui/body_renderers/base.py
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import ClassVar, TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload
    from hermes_cli.tui.services.tools import ToolCallState
    from hermes_cli.tui.tool_panel.density import DensityTier
    from textual.widget import Widget
    from hermes_cli.tui.body_renderers._grammar import SkinColors


class BodyRenderer(ABC):
    kind: ClassVar["ResultKind"]
    supports_streaming: ClassVar[bool] = False

    # Phases at which this renderer is willing to be picked. Subclasses may
    # override to narrow further (e.g. SearchRenderer wants COMPLETING|DONE
    # only, never STREAMING; JsonRenderer might refuse COMPACT).
    accepted_phases: ClassVar[frozenset["ToolCallState"]] = frozenset()

    @classmethod
    def accepts(cls, phase: "ToolCallState", density: "DensityTier") -> bool:
        """Return True iff this renderer is willing to render at (phase, density).

        Default policy: accept any phase in {COMPLETING, DONE} at any density.
        Override `accepted_phases` to widen, override `accepts` to compose with
        density predicates.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        allowed = cls.accepted_phases or {ToolCallState.COMPLETING, ToolCallState.DONE}
        return phase in allowed
```

The two-knob design (a class attribute `accepted_phases` plus an overridable
classmethod `accepts`) lets simple renderers declare a phase set declaratively,
while letting density-aware renderers (planned for follow-ups) override the
classmethod to combine phase and density logic.

### Behavior table

| Renderer subclass | `accepted_phases` | `accepts(STREAMING, *)` | `accepts(COMPLETING, *)` | `accepts(DONE, *)` |
|-------------------|-------------------|-------------------------|--------------------------|--------------------|
| Default (all current Phase C renderers) | `frozenset()` (= `{COMPLETING, DONE}`) | False | True | True |
| Future override that opts into STREAMING | `{STREAMING, COMPLETING, DONE}` | True | True | True |

### Tests (5)

- `test_default_accepts_completing_done` — `FallbackRenderer.accepts(COMPLETING, DEFAULT) is True`; same for `DONE`
- `test_default_rejects_streaming` — `FallbackRenderer.accepts(STREAMING, DEFAULT) is False`
- `test_default_rejects_started_generated` — `FallbackRenderer.accepts(STARTED, DEFAULT) is False`; same for `GENERATED`
- `test_accepted_phases_overridable` — subclass with `accepted_phases = frozenset({ToolCallState.STREAMING, ToolCallState.DONE})` accepts `STREAMING` and `DONE` but not `COMPLETING`
- `test_accepts_density_independence_default` — default `accepts` returns same value for `COMPACT`, `DEFAULT`, `HERO`, `TRACE` at fixed phase

---

## R-2A-2 — `pick_renderer` signature: required `phase` and `density` kwargs

### Problem

`pick_renderer(cls_result, payload)` does not know what phase the caller is in,
so its rules are written assuming Phase C (post-streaming). Move 2b will fold
the streaming hierarchy into this same registry; the signature has to grow now
so that change is mechanical.

```python
# hermes_cli/tui/body_renderers/__init__.py:55 — current
def pick_renderer(
    cls_result: "ClassificationResult",
    payload: "ToolPayload",
) -> type[BodyRenderer]:
```

### Fix

Make `phase` and `density` required keyword-only arguments. Filter the REGISTRY
through `r.accepts(phase, density)` before applying existing confidence rules.

```python
# hermes_cli/tui/body_renderers/__init__.py
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_panel.density import DensityTier

def pick_renderer(
    cls_result: "ClassificationResult",
    payload: "ToolPayload",
    *,
    phase: ToolCallState,
    density: DensityTier,
) -> type[BodyRenderer]:
    """Select best renderer for (cls_result, payload, phase, density).

    Selection is the existing confidence-and-category logic, filtered through
    BodyRenderer.accepts(phase, density). A renderer that does not accept the
    current context is skipped entirely; the registry falls through to the
    next candidate. If no renderer in the REGISTRY accepts the context,
    FallbackRenderer is returned (and FallbackRenderer.accepts is asserted
    True for all post-streaming phases — see R-2A-3).
    """
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ResultKind

    # Rule 1: SHELL — TEXT always stays; non-TEXT with low confidence stays too.
    # ShellOutputRenderer must accept (phase, density) for this short-circuit
    # to fire; otherwise we fall through to general selection.
    if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
        if cls_result.kind == ResultKind.TEXT or cls_result.confidence < 0.8:
            if ShellOutputRenderer.accepts(phase, density):
                return ShellOutputRenderer

    # Rule 2: EMPTY → EmptyStateRenderer (when accepted)
    if cls_result.kind == ResultKind.EMPTY and EmptyStateRenderer.accepts(phase, density):
        return EmptyStateRenderer

    # Rule 3: confidence > 0.5 AND non-TEXT/EMPTY → try specialized renderer.
    if cls_result.confidence > 0.5 and cls_result.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
        if cls_result.confidence < 0.7:
            object.__setattr__(cls_result, "_low_confidence_disclosed", True)
        for r in REGISTRY:
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r

    # Rule 4: Fallback — must always accept post-streaming phases.
    return FallbackRenderer
```

### Behavior table

| Inputs | Pre-spec result | Post-spec result |
|--------|-----------------|------------------|
| `pick_renderer(cls, payload, phase=COMPLETING, density=DEFAULT)`, all renderers default | unchanged | unchanged (default `accepts` returns True for COMPLETING) |
| `pick_renderer(cls, payload, phase=STREAMING, density=DEFAULT)` | n/a (callers never invoked at STREAMING) | `FallbackRenderer` (no Phase C renderer accepts STREAMING under default policy) |
| `pick_renderer(cls, payload, ...)` missing kwargs | accepted | `TypeError` at call time |

### Tests (8)

- `test_pick_renderer_requires_phase_kwarg` — calling without `phase=` raises `TypeError`
- `test_pick_renderer_requires_density_kwarg` — calling without `density=` raises `TypeError`
- `test_pick_renderer_phase_done_density_default_existing_behavior` — for every existing test fixture, result with `phase=DONE, density=DEFAULT` matches pre-spec result
- `test_pick_renderer_phase_streaming_falls_back` — JSON-classified payload at `phase=STREAMING` returns `FallbackRenderer` (default `accepts` rejects STREAMING)
- `test_pick_renderer_filters_by_accepts_skips_to_next` — fake renderer with `accepts() -> False` registered ahead of `JsonRenderer` is skipped; `JsonRenderer` is returned
- `test_pick_renderer_shell_short_circuit_respects_accepts` — `ShellOutputRenderer.accepts` patched to False at given phase → SHELL TEXT payload falls through to FallbackRenderer instead of ShellOutputRenderer
- `test_pick_renderer_empty_short_circuit_respects_accepts` — `EmptyStateRenderer.accepts` patched to False → EMPTY payload returns FallbackRenderer
- `test_pick_renderer_density_passed_through` — fake renderer captures `(phase, density)` it is asked about; receives exact tuple given to `pick_renderer`

---

## R-2A-3 — `FallbackRenderer.accepts` invariant

### Problem

R-2A-2 returns `FallbackRenderer` unconditionally as the last-resort branch. If
a future override accidentally narrows `FallbackRenderer.accepts` to reject
some `(phase, density)` pair, the registry returns a renderer that has
declared it cannot render — silent contract violation.

### Fix

Add an explicit invariant test (no production code change required; the
default `accepted_phases` already keeps `FallbackRenderer` permissive). Lock it
in with a test so future refactors of `FallbackRenderer` cannot break Rule 4
without a visible failure.

### Tests (3)

- `test_fallback_accepts_completing_default` — `FallbackRenderer.accepts(COMPLETING, DEFAULT) is True`
- `test_fallback_accepts_done_all_densities` — `FallbackRenderer.accepts(DONE, t)` is True for `t` in `{HERO, DEFAULT, COMPACT, TRACE}`
- `test_fallback_accepts_completing_all_densities` — same matrix for `COMPLETING`

---

## R-2A-4 — Migrate `_completion._maybe_swap_renderer` call site

### Problem

`_completion.py:246` calls `pick_renderer(result, payload)` without phase or
density. Phase is implicit (the call only fires once at `COMPLETING`), and
density is ignored entirely.

```python
# hermes_cli/tui/tool_panel/_completion.py:246 — current
renderer_cls = pick_renderer(result, payload)
```

### Fix

Read phase and density from the block's `ToolCallViewState`. The view-state is
reachable via `self._lookup_view_state()` (defined in `_core.py:238`; returns
`None` if the service has not registered a view for this panel's tool_call_id).
Pass phase and density through as kwargs.

```python
# hermes_cli/tui/tool_panel/_completion.py
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.services.tools import ToolCallState

def _maybe_swap_renderer(self, result, payload) -> None:
    try:
        self.remove_class("--streaming")
    except Exception:
        pass
    try:
        from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
        from hermes_cli.tui.tool_payload import ResultKind
        from hermes_cli.tui.tool_category import ToolCategory

        if result.kind in (ResultKind.TEXT, ResultKind.EMPTY):
            return
        if self._category == ToolCategory.SHELL:
            return

        view = self._lookup_view_state()
        phase = view.state if view is not None else ToolCallState.COMPLETING
        density = view.density if view is not None else DensityTier.DEFAULT

        renderer_cls = pick_renderer(result, payload, phase=phase, density=density)
        if renderer_cls is FallbackRenderer:
            return
        self._swap_renderer(renderer_cls, payload, result)
    except Exception:
        _log.exception("Tool body renderer swap failed")
```

The fallback (`view is None → COMPLETING/DEFAULT`) preserves current behaviour
for any defensive code path that constructs a panel without a view-state. It
must be a fallback, not a hard requirement, because `_maybe_swap_renderer` is
called from arbitrary completion paths and the cost of a hard `AssertionError`
here is much higher than the cost of a shrugged-off default.

The `_log.debug` → `_log.exception` upgrade fulfils the project rule that
swallows must scream loudly.

### Tests (5)

- `test_completion_swap_passes_phase_completing` — fake `pick_renderer` captures kwargs; receives `phase=ToolCallState.COMPLETING`
- `test_completion_swap_passes_density_from_view_state` — view-state with `density=DensityTier.COMPACT`; captured kwargs include `density=DensityTier.COMPACT`
- `test_completion_swap_fallback_when_view_state_missing` — `_lookup_view_state` patched to return `None`; captured kwargs include `phase=COMPLETING, density=DEFAULT`
- `test_completion_swap_logs_exception_on_failure` — `pick_renderer` raises `RuntimeError`; `caplog` shows ERROR-level record with traceback (was `_log.debug`)
- `test_completion_swap_no_op_for_text_kind` — `result.kind = TEXT`; `pick_renderer` is never called (existing guard preserved)

---

## R-2A-5 — Migrate `_actions.force_renderer` call site

### Problem

`_actions.py:629` calls `pick_renderer(cls_result, payload)` from the user's
`r` keypress. This path is independent of `_completion._maybe_swap_renderer`
and silently swallows all exceptions (`except Exception: pass` at line 631),
which violates the project rule.

### Fix

Mirror R-2A-4: read phase and density via `_lookup_view_state()` with the same
fallback, pass as kwargs, replace bare swallow with `_log.exception`.

```python
# hermes_cli/tui/tool_panel/_actions.py
def force_renderer(self, kind: "ResultKind") -> None:
    self._forced_renderer_kind = kind
    try:
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.services.tools import ToolCallState

        output_raw = self.copy_content()
        payload = ToolPayload(
            tool_name=self._tool_name,
            category=self._category,
            args=self._tool_args or {},
            input_display=None,
            output_raw=output_raw,
            line_count=self._body_line_count(),
        )
        cls_result = ClassificationResult(kind=kind, confidence=1.0)

        view = self._lookup_view_state()
        phase = view.state if view is not None else ToolCallState.DONE
        density = view.density if view is not None else DensityTier.DEFAULT

        renderer_cls = pick_renderer(cls_result, payload, phase=phase, density=density)
        self._swap_renderer(renderer_cls, payload, cls_result)
    except Exception:
        _log.exception("force_renderer failed for kind=%s", kind)
```

The default phase here is `DONE` rather than `COMPLETING` because the user can
only press `r` after completion — different fallback than R-2A-4 because the
implicit prior was different.

### Tests (4)

- `test_force_renderer_passes_phase_done_default` — view-state missing; captured kwargs include `phase=DONE`
- `test_force_renderer_passes_density_from_view_state` — view-state with `density=COMPACT`; captured kwargs include `density=COMPACT`
- `test_force_renderer_uses_view_state_phase_when_present` — view-state with `state=COMPLETING`; captured kwargs include `phase=COMPLETING` (not `DONE` fallback)
- `test_force_renderer_logs_exception_on_failure` — `pick_renderer` raises; ERROR record with traceback in caplog

---

## R-2A-6 — Update existing `pick_renderer` tests for new signature

### Problem

`tests/tui/test_render_shell_selection_streaming.py:371-440`,
`tests/tui/test_renderer_swap.py`, and
`tests/tui/test_tool_body_renderer_regression.py:408-422` (and any other test
that calls `pick_renderer` positionally) will break with `TypeError` once
R-2A-2 lands.

### Fix

Sweep all existing call sites in the test suite. Add `phase=ToolCallState.DONE,
density=DensityTier.DEFAULT` to every existing call. This pins the regression
contract: every behaviour those tests pin today is the post-spec behaviour at
`(DONE, DEFAULT)` (the implicit context they were written under).

```python
# example transformation, applied uniformly
- assert pick_renderer(cls, payload) is DiffRenderer
+ assert pick_renderer(cls, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT) is DiffRenderer
```

This is mechanical; one editor sweep per test file. No new test logic — just
parameter additions. The changes are not part of the new test count for this
spec but the spec **must** include this sweep, because R-2A-2 is a hard
breaking change to a function 25+ tests rely on.

### Tests (4 — sweep verification, not new behaviour)

- `test_existing_render_selection_tests_pass` — meta-check that the full file `tests/tui/test_render_shell_selection_streaming.py` runs green after sweep (run as `pytest -q tests/tui/test_render_shell_selection_streaming.py`)
- `test_existing_renderer_swap_tests_pass` — same for `tests/tui/test_renderer_swap.py`
- `test_existing_tool_body_renderer_regression_tests_pass` — same for `tests/tui/test_tool_body_renderer_regression.py` (has 3 bare `pick_renderer(cls_result, payload)` calls at lines 408, 415, 422 that need updating)
- `test_no_remaining_positional_pick_renderer_in_tests` — `grep -RIn "pick_renderer(" tests/tui/ | grep -v "phase="` returns no lines

---

## Implementation order

1. **R-2A-1** first — adds the `accepts()` API surface but does not change any
   call site or selection result. Low risk; can land alone.
2. **R-2A-2** second — changes `pick_renderer` signature. Breaks call sites
   immediately, so must land in the same PR as R-2A-3, R-2A-4, R-2A-5, R-2A-6.
3. **R-2A-3** in the same PR — the invariant test for FallbackRenderer.
4. **R-2A-4** and **R-2A-5** in the same PR — both call sites migrated
   together so the breaking change to `pick_renderer` is atomic.
5. **R-2A-6** in the same PR — existing tests adapted in the same commit so
   CI is green at every commit boundary.

R-2A-1 is splittable (lands first as a no-op refactor); 2A-2 through 2A-6 must
ship together.

---

## Non-goals (explicit)

- **Streaming renderer hierarchy untouched.** `StreamingBodyRenderer` and its
  subclasses (`PlainBodyRenderer`, `ShellRenderer`, etc.) keep their current
  selection paths. Move 2b folds them in.
- **No renderer overrides `accepts()` in this spec.** Every renderer keeps the
  default. Density-aware behaviour (e.g. `JsonRenderer` refusing COMPACT) is
  follow-up work and explicitly out of scope.
- **No new tier values.** This spec consumes whatever tiers Move 1 ships
  with — currently `{DEFAULT, COMPACT}` plus the reserved `{HERO, TRACE}` from
  the axis-bus enum.
- **No registry ordering change.** REGISTRY list order from
  `body_renderers/__init__.py:42` is preserved verbatim.
- **No user-visible UI affordance** like the `r` key cycling KIND. The
  consolidation plan flags this as optional and a separate spec.

---

## Risk

Medium. Pure plumbing change but every call site to `pick_renderer` is a hard
break. Mitigations:

- R-2A-6 sweep is mechanical, fully automatable; failures show up as
  `TypeError` in CI immediately.
- Default `accepts()` behaviour is identical to today's implicit policy; the
  fixture-based regression tests in R-2A-2 (test 3) lock this in.
- View-state fallback in R-2A-4 / R-2A-5 means even if Move 3 wiring has a
  gap, the registry behaves as it does today rather than crashing.

---

## Test file layout

```python
# tests/tui/test_renderer_registry_context.py

class TestAcceptsDefault:        ...   # 5 tests  (R-2A-1)
class TestPickRendererSignature: ...   # 8 tests  (R-2A-2)
class TestFallbackInvariant:     ...   # 3 tests  (R-2A-3)
class TestCompletionCallSite:    ...   # 5 tests  (R-2A-4)
class TestForceRendererCallSite: ...   # 4 tests  (R-2A-5)
class TestExistingTestSweep:     ...   # 4 tests  (R-2A-6 — meta)
# Total: 29 tests
```

All tests use targeted fakes for `ToolCallViewState`, `ToolPayload`,
`ClassificationResult`. No full app runs needed — `pick_renderer` is a pure
function and the call-site migrations are testable with bare instances of
`_completion`/`_actions` mixin classes with `_lookup_view_state` patched or
overridden to return a stub view-state or `None`.
