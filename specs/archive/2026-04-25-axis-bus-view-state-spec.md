# Tool Block — Axis Bus on ToolCallViewState Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Consolidation Plan Move 3 (foundational axis bus)
**Test file:** `tests/tui/test_view_state_axis_bus.py`
**Estimated tests:** 14

---

## Summary

`ToolCallViewState` already carries the PHASE axis (`state: ToolCallState`).
KIND and DENSITY live in scattered private flags today: classifier results
are held by whoever last called `pick_renderer` (`_completion._update_kind_from_classifier`),
collapse/density lives in `ToolPanel.collapsed` + `_auto_collapsed` +
`_user_collapse_override`, and header trim has its own local trim state. This
spec co-locates KIND and DENSITY onto `ToolCallViewState` and adds a tiny
observer hook so subscribers can react to axis changes uniformly.

**Pure refactor with one behavioural narrowing**: classifier runs exactly
once at `COMPLETING` and the result is stamped onto view-state. No renderer
wiring, no resolver, no new tier behaviour — those land in moves 1 and 2.

DENSITY field is added with a default and a setter, but the only writer
remains `ToolPanel`'s existing collapse code path (mirrored onto view-state
through the same setter). Move 1 will replace that mirror with the resolver.

---

## AXIS-1 — Add `DensityTier` enum

### Problem

Density is implicit today: `ToolPanel.collapsed: reactive[bool]` plus the
header's `_DROP_ORDER` tail-trim each compute their own visual budget. There
is no shared vocabulary for tier and no place to put it. Move 1 needs an
enum to write into; defining it here decouples that work.

### Fix

New module `hermes_cli/tui/tool_panel/density.py`:

```python
"""DensityTier — shared vocabulary for the DENSITY axis.

Resolver and write-sites land in Move 1. This module exists so view-state
and renderer code can import a stable type now.
"""
from __future__ import annotations
from enum import Enum


class DensityTier(str, Enum):
    """Tier ordering: HERO < DEFAULT < COMPACT < TRACE (more → tighter)."""
    HERO    = "hero"     # reserved; used by Move 1 follow-up
    DEFAULT = "default"  # current expanded ToolPanel
    COMPACT = "compact"  # current `collapsed=True` ToolPanel
    TRACE   = "trace"    # reserved; used by Move 1 follow-up

    @property
    def rank(self) -> int:
        return _RANKS[self]


_RANKS = {
    DensityTier.HERO:    0,
    DensityTier.DEFAULT: 1,
    DensityTier.COMPACT: 2,
    DensityTier.TRACE:   3,
}
```

### Behavior table

| Tier | rank | Maps to today |
|------|------|---------------|
| HERO    | 0 | (none — reserved) |
| DEFAULT | 1 | `ToolPanel.collapsed = False` |
| COMPACT | 2 | `ToolPanel.collapsed = True` |
| TRACE   | 3 | (none — reserved) |

### Tests (3)

- `test_density_tier_str_value` — each member has expected string value
- `test_density_tier_rank_ordering` — `HERO.rank < DEFAULT.rank < COMPACT.rank < TRACE.rank`
- `test_density_tier_is_str_enum` — `DensityTier.DEFAULT == "default"` (str-Enum)

---

## AXIS-2 — Add `kind` and `density` fields to `ToolCallViewState`

### Problem

`ToolCallViewState` (services/tools.py:38) holds PHASE (`state`) but no
KIND or DENSITY. Subscribers cannot read these without reaching into private
panel attributes.

```python
# services/tools.py:37-56 — current
@dataclass
class ToolCallViewState:
    ...
    state: ToolCallState
    block: "Any | None"
    ...
    is_error: bool = False
    error_kind: "str | None" = None
    children: "list[str]" = _field(default_factory=list)
```

### Fix

Add two additive fields — both default-`None`/default-`DEFAULT` so existing
construction sites need no edits.

```python
# services/tools.py — add imports
from hermes_cli.tui.tool_panel.density import DensityTier

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ClassificationResult

@dataclass
class ToolCallViewState:
    ...
    children: "list[str]" = _field(default_factory=list)
    # AXIS-2: KIND axis — stamped once at COMPLETING by the classifier.
    kind: "ClassificationResult | None" = None
    # AXIS-2: DENSITY axis — Move 1 replaces this mirror with the resolver.
    density: DensityTier = DensityTier.DEFAULT
    # AXIS-3: per-instance watcher list. Plain callable list, not Textual reactive.
    # Note: `repr=False, compare=False` suppresses repr/equality, but
    # `dataclasses.asdict()` will still include `_watchers: []`. This is
    # acceptable since view-states are never serialised today; revisit if
    # that changes.
    _watchers: "list[_AxisWatcher]" = _field(default_factory=list, repr=False, compare=False)
```

### Behavior table

| Field    | Default              | Lifecycle                          |
|----------|----------------------|------------------------------------|
| `kind`   | `None`               | Stamped once during `COMPLETING` (AXIS-4) |
| `density`| `DensityTier.DEFAULT`| Mirrored from `ToolPanel.collapsed` until Move 1 (AXIS-5) |

### Tests (3)

- `test_view_state_kind_default_none` — fresh `ToolCallViewState` has `kind is None`
- `test_view_state_density_default_default` — fresh view-state has `density == DensityTier.DEFAULT`
- `test_view_state_existing_callsites_compile` — call existing `ToolRenderingService` paths that build view-states (`gen_start_block`, `start_tool_block`) without passing the new fields; instances construct successfully with defaults

---

## AXIS-3 — Per-instance watcher hook

### Problem

Subscribers (header, body, footer, future resolver) must react to axis
changes. Plain dataclass field assignment does not fire callbacks.
Centralising via Textual reactive doesn't work — `ToolCallViewState` is a
plain dataclass, not a `Widget`/`DOMNode`. Pick a small observer pattern
to match existing service style.

### Fix

Add a tiny `_AxisWatcher` and `set_axis()` helper inside `services/tools.py`.

```python
# services/tools.py — alongside ToolCallViewState
# Add to module-level imports (if not already present):
import logging
from typing import Any, Callable, Literal

_log = logging.getLogger(__name__)  # omit if already declared in module

AxisName = Literal["state", "kind", "density"]
_AxisWatcher = Callable[["ToolCallViewState", AxisName, Any, Any], None]


def add_axis_watcher(view: ToolCallViewState, watcher: _AxisWatcher) -> None:
    """Register a watcher. Called as watcher(view, axis, old, new) after each set_axis."""
    view._watchers.append(watcher)


def remove_axis_watcher(view: ToolCallViewState, watcher: _AxisWatcher) -> None:
    """Best-effort remove; silent if absent."""
    try:
        view._watchers.remove(watcher)
    except ValueError:
        pass  # already gone — safe


def set_axis(view: ToolCallViewState, axis: AxisName, value: Any) -> None:
    """Single mutation entry point that fires watchers.

    Direct field assignment still works (existing call sites unchanged); only
    callers that want change notifications must route through set_axis.
    """
    old = getattr(view, axis)
    if old == value:
        return
    setattr(view, axis, value)
    for w in list(view._watchers):
        try:
            w(view, axis, old, value)
        except Exception:
            _log.exception("axis watcher failed (axis=%s); continuing", axis)
```

### Behavior table

| Call                         | Field changed? | Watchers fired? |
|------------------------------|----------------|-----------------|
| `set_axis(v, "kind", new)` where `v.kind != new` | Yes | Yes |
| `set_axis(v, "kind", same)` (value equals current) | No | No |
| `set_axis(v, "density", DEFAULT)` on fresh view | No (already default) | No |
| Watcher raises exception     | Field still updated | Remaining watchers still fire; error logged with traceback |
| `add_axis_watcher` then mutate axis directly (`v.kind = ...`) | Yes | No (bypasses set_axis — documented) |

### Tests (4)

- `test_set_axis_fires_watcher_with_old_and_new` — watcher receives `(view, "kind", old, new)` once
- `test_set_axis_no_op_when_unchanged` — equal value skips watcher invocation
- `test_set_axis_watcher_exception_isolated` — first watcher raises; second still runs; field is still updated; `_log.exception` called
- `test_remove_axis_watcher_idempotent` — calling remove twice is safe (no `ValueError`)

---

## AXIS-4 — Stamp `kind` exactly once at `COMPLETING`

### Problem

Classifier runs inside `_ToolPanelCompletionMixin._update_kind_from_classifier`
(`tool_panel/_completion.py:173`). Result lives only as a local in
`_maybe_swap_renderer`. Subscribers cannot read KIND without re-classifying.

We want one write site, fired exactly once on the COMPLETING transition,
storing onto view-state.

### Fix

In `services/tools.py::complete_tool_call`, between
`view.state = ToolCallState.COMPLETING` and the close-block call, run the
classifier on whatever output is available and stamp the result via
`set_axis`. Keep the existing `_update_kind_from_classifier` call inside
the panel for now — both paths produce identical results. Move 2 will
delete the panel-local copy and have renderers read `view.kind` directly.

```python
# services/tools.py — complete_tool_call
# (locate the block that sets COMPLETING state and add the stamp call after it)

if view is not None:
    set_axis(view, "state", ToolCallState.COMPLETING)
    self._stamp_kind_on_completing(view, result_lines)

# elsewhere in ToolRenderingService

def _stamp_kind_on_completing(
    self,
    view: ToolCallViewState,
    result_lines: "list[str] | None",
) -> None:
    """AXIS-4: classify once at COMPLETING and stamp onto view-state.

    Idempotent: only writes when view.kind is None. Exceptions are logged
    and swallowed — classifier failure must never break completion.
    """
    if view.kind is not None:
        return  # already stamped (defensive — shouldn't happen)
    try:
        from hermes_cli.tui.content_classifier import classify_content
        from hermes_cli.tui.tool_payload import ToolPayload
        output_raw = "\n".join(result_lines) if result_lines else ""
        # Note: verify ToolPayload's actual constructor signature before
        # implementing; omit any field that ToolPayload does not declare.
        payload = ToolPayload(
            tool_name=view.tool_name,
            category=view.category,
            args=view.args or {},
            input_display=None,
            output_raw=output_raw,
        )
        result = classify_content(payload)
    except Exception:
        _log.exception("AXIS-4: classifier failed during COMPLETING; leaving kind=None")
        return
    set_axis(view, "kind", result)
```

### Behavior table

| Entry to `complete_tool_call` | `view.kind` before | `view.kind` after | Watchers fired |
|-------------------------------|--------------------|--------------------|-----------------|
| First call (DONE path)        | `None`             | `ClassificationResult` | state, kind |
| First call (ERROR path)       | `None`             | `ClassificationResult` (likely TEXT/EMPTY) | state, kind |
| Idempotent re-entry (already DONE) | `<ClassificationResult>` (not None — guard fires) | unchanged | none |
| Classifier raises             | `None`             | `None` (exception logged) | state only |
| `result_lines is None`        | `None`             | classifier sees empty `output_raw`, returns `EMPTY` kind | state, kind |

### Tests (3)

- `test_complete_tool_call_stamps_kind` — call `complete_tool_call` with
  `result_lines=["foo"]`; assert `view.kind` is a `ClassificationResult`
  whose `kind` matches `classify_content` on the same payload
- `test_complete_tool_call_kind_watcher_fires` — register watcher before
  completion; assert it sees `axis="kind", old=None, new=<result>`
- `test_complete_tool_call_classifier_error_safe` — patch `classify_content`
  to raise; assert `complete_tool_call` still completes (state→DONE),
  `view.kind is None`, `_log.exception` called

---

## AXIS-5 — Mirror `density` from existing collapse path

### Problem

DENSITY's real owner lands in Move 1 (resolver). For now we still need
the field to track today's binary collapse so that subscribers added
between this spec and Move 1 see correct values.

### Fix

In `tool_panel/_completion.py::_apply_complete_auto_collapse` (around line
320 where `_auto_collapsed` is set) and in `_actions.py::action_toggle_collapse`,
add a one-line mirror after the existing `self.collapsed = ...` assignment:

```python
# tool_panel/_completion.py — after self.collapsed = should_collapse
self._mirror_density_to_view_state()

# tool_panel/_actions.py — after self.collapsed = not self.collapsed
self._mirror_density_to_view_state()

# new helper on ToolPanel (place in _core.py)
def _mirror_density_to_view_state(self) -> None:
    """AXIS-5: keep view-state.density in sync with self.collapsed.

    Move 1 replaces this with the DensityResolver. Best-effort: silent if
    view lookup fails — UI keeps working, watchers just miss this update.
    """
    from hermes_cli.tui.tool_panel.density import DensityTier
    from hermes_cli.tui.services.tools import set_axis
    view = self._lookup_view_state()
    if view is None:
        return  # block not yet wired to a view-state — fine
    tier = DensityTier.COMPACT if self.collapsed else DensityTier.DEFAULT
    set_axis(view, "density", tier)
```

`_lookup_view_state()` is a tiny helper that does a direct key lookup:
`self.app.tool_rendering_service._tool_views_by_id.get(self.tool_call_id)`.
Return `None` when `self.tool_call_id` is `None` or the key is absent (panel not yet
registered). Do **not** walk the dict by comparing `block` references — the ID lookup
is O(1) and avoids stale reference issues.

### Behavior table

| `self.collapsed` | `view.density` after mirror |
|------------------|-----------------------------|
| `False`          | `DensityTier.DEFAULT`       |
| `True`           | `DensityTier.COMPACT`       |
| panel not yet wired to view | unchanged (default) |

### Tests (1)

- `test_collapse_toggle_mirrors_density` — set up a `ToolCallViewState`
  with a `block` reference, register a watcher, toggle `collapsed` via
  `action_toggle_collapse`; assert watcher fires with
  `axis="density", old=DEFAULT, new=COMPACT`, then `COMPACT → DEFAULT`
  on second toggle

---

## Implementation order

1. **AXIS-1** — new `density.py` module. Zero callers. Land first; nothing else can import the type without it.
2. **AXIS-2 + AXIS-3** — view-state field additions and `set_axis`/watcher helpers. Both touch `services/tools.py` and must land in the same commit: the `_AxisWatcher` type alias (AXIS-3) must be defined before type checkers resolve the `_watchers` field annotation (AXIS-2). Default values mean every existing construction site still compiles.
3. **AXIS-4** — classifier stamp at COMPLETING. First real write to `kind`.
4. **AXIS-5** — collapse → density mirror. Closes the loop so DENSITY field is non-stale until Move 1.

---

## Out of scope (explicitly)

- No DensityResolver — Move 1.
- No removal of `_auto_collapsed`/`_user_collapse_override` — Move 1.
- No subscriber wiring inside renderers/header/footer — Move 2.
- No removal of `_update_kind_from_classifier` panel-local copy — Move 2.
- Watchers are deliberately plain callables, not `Textual reactive`. Plan
  explicitly leaves the choice to "whichever matches existing services" —
  services use plain observer lists today.
- HERO and TRACE tiers are reserved enum values only; no resolver writes
  them. Plan calls this out: "Don't introduce new tier values yet … start
  with COMPACT + DEFAULT."

---

## Test file layout

```python
# tests/tui/test_view_state_axis_bus.py

class TestDensityTier: ...                    # 3 tests   (AXIS-1)
class TestViewStateFields: ...                # 3 tests   (AXIS-2)
class TestSetAxisWatcher: ...                 # 4 tests   (AXIS-3)
class TestKindStampOnCompleting: ...          # 3 tests   (AXIS-4)
class TestDensityMirrorFromCollapse: ...      # 1 test    (AXIS-5)
# Total: 14 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks for
`ToolRenderingService`. AXIS-5's mirror test needs a mounted `ToolPanel`
to exercise `action_toggle_collapse`, so it uses `pilot.run_test` with a
minimal app harness following existing `test_tool_panel.py` patterns.
