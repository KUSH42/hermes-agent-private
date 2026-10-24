# Resize — Cross-Cutting Cleanup

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** RZ-CL-M1, RZ-CL-M2, RZ-CL-M8, RZ-CL-L2, RZ-CL-L5
**Test file:** `tests/tui/test_resize_cleanup.py`
**Estimated tests:** 11 (12th deferred — M1 RZ-OV coordination test lands after RZ-OV-M4/M5)

---

## Summary

Five cleanups across the resize subsystem with no new behaviour: unify
the size source (event.size vs app.size), align Nameplate's ad-hoc
hysteresis with `crosses_threshold`, rename PaneManager's misleading
`on_resize` to disambiguate from Textual's hook, formalize the
`crosses_threshold` initial-state contract, and unify event type
annotations.

---

## RZ-CL-M1 — Unify resize size source to `event.size`

### Problem

Most handlers read `event.size.width`. `tools_overlay.py:445-451` reads
`self.app.size.width` instead:

```python
def on_resize(self) -> None:
    w = self.app.size.width
    ...
```

During cascade, `event.size` is the new size of the resized widget;
`self.app.size` is whatever Textual has currently applied to the screen,
which can transiently differ from the per-widget cascade. Mixing sources
causes off-by-one threshold flips during rapid drag.

### Fix

Take `event` as a parameter (`def on_resize(self, event: events.Resize)`),
read `event.size.width`. Same change for `widgets/overlays.py:374`
(KeymapOverlay) and `:838` (HistorySearchOverlay) **after** their dedicated
specs land — coordinate ordering with RZ-OV-M4 and RZ-OV-M5.

```python
def on_resize(self, event: events.Resize) -> None:
    w = event.size.width
    self._term_w = w
    if crosses_threshold(self._last_resize_w, w, THRESHOLD_NARROW) and w < THRESHOLD_NARROW:
        self.app._flash_hint("⚠  terminal too narrow for /tools overlay", 2.0)
        self.dismiss_overlay()
    self._last_resize_w = w
```

### Tests (2 in this spec; 1 deferred)

- `test_tools_overlay_uses_event_size` — patch `self.app.size.width = 200`,
  fire on_resize with `event.size.width = 50`, assert dismiss triggered
  (proves event.size won, not app.size).
- `test_tools_overlay_signature_takes_event` — `inspect.signature(...)`,
  assert single positional `event`.
- *(deferred)* `test_keymap_and_history_signatures_take_event` — same
  signature check for KeymapOverlay and HistorySearchOverlay; lives in the
  RZ-OV spec and runs after RZ-OV-M4/M5 land.

---

## RZ-CL-M2 — Nameplate: replace ad-hoc hysteresis with `crosses_threshold`

### Problem

`widgets/nameplate.py:228-234`:

```python
def on_resize(self, event: Any) -> None:
    new_w = getattr(getattr(event, "size", None), "width", self._canvas_width)
    from hermes_cli.tui.resize_utils import HYSTERESIS
    if abs(new_w - self._canvas_width) > HYSTERESIS * 2:
        self._canvas_width = new_w
        self.refresh()
```

`abs(new_w - self._canvas_width) > HYSTERESIS * 2` is delta-gated, not
threshold-gated. It re-renders on **any** change > 4 cols, regardless of
whether the change crosses a meaningful boundary. Slow incremental drag
that never crosses a boundary still triggers many refreshes; fast drag
across a boundary may or may not trigger depending on snapshot timing.

There is no Nameplate-specific column threshold. The widget uses canvas
width directly for animation positioning. The intent of the existing
guard is "only refresh when meaningfully wider/narrower". The right
abstraction is a delta gate, not a threshold gate.

### Fix

Two options:

**Option A (preferred)**: keep delta gate but use a single named constant
in `resize_utils.py` to make intent explicit.

```python
# resize_utils.py
NAMEPLATE_REFRESH_DELTA = 4  # cols; below this no canvas resize is observable

# nameplate.py
from hermes_cli.tui.resize_utils import NAMEPLATE_REFRESH_DELTA

def on_resize(self, event: events.Resize) -> None:
    new_w = event.size.width
    if abs(new_w - self._canvas_width) >= NAMEPLATE_REFRESH_DELTA:
        self._canvas_width = new_w
        self.refresh()  # C-6: repaint after canvas-width change
    self._last_nameplate_w = new_w  # always track for external readers
```

**Boundary note**: The existing code uses `> HYSTERESIS * 2` (i.e. `> 4`),
meaning a delta of exactly 4 does NOT trigger. The replacement uses `>= 4`,
meaning a delta of exactly 4 DOES trigger. This is intentional: the constant
is named "REFRESH_DELTA" and `>= delta` is the conventional inclusive
interpretation ("refresh if delta is at least this many columns"). The
behavioural change at the exact boundary (delta == 4) is negligible for
animation — 4-column changes are imperceptible without a repaint — but the
inclusive form avoids an off-by-one surprise.

**Option B**: introduce a `delta_exceeds(old, new, delta)` helper
alongside `crosses_threshold` for delta-style gates.

This spec adopts Option A (smaller surface).

### Tests (3)

- `test_constant_in_resize_utils` — assert `NAMEPLATE_REFRESH_DELTA == 4`.
- `test_delta_below_constant_no_refresh` — `_canvas_width=80`, fire (82,_),
  assert `refresh` not called.
- `test_delta_at_or_above_constant_refreshes` — `_canvas_width=80`, fire
  (84,_), assert `refresh` called and `_canvas_width=84`.

---

## RZ-CL-M8 — Rename `PaneManager.on_resize` → `update_for_size`

### Problem

`pane_manager.py:192`:

```python
def on_resize(self, term_w: int, term_h: int) -> bool:
    """Called from _flush_resize. Returns True if mode changed."""
```

This is **not** a Textual event handler — `PaneManager` is not a `DOMNode`.
The name `on_resize` collides with Textual's auto-dispatched hook
convention (Textual maps `on_<event>` to handlers via reflection). A
future move of `PaneManager` into a Widget would silently start receiving
real Resize events and double-fire.

### Fix

Rename to `update_for_size`. Update all call sites (production + tests):

| File | Line(s) | Notes |
|------|---------|-------|
| `hermes_cli/tui/pane_manager.py` | 192 | definition |
| `hermes_cli/tui/app.py` | 1060 | only production caller |
| `tests/tui/test_pane_manager.py` | 153, 159, 167, 172, 180, 184, 190 | 7 direct calls |
| `tests/tui/test_pane_responsive.py` | 51, 57, 60, 66, 67, 81, 89, 93, 99, 102, 109, 111, 116, 118, 235, 396 | 16 calls |

Worktree copies (`.claude/worktrees/`) are not in scope — they are
development artifacts with their own lifecycle and are excluded from
this rename.

Keep return semantics (bool indicating mode change).

```python
# pane_manager.py
def update_for_size(self, term_w: int, term_h: int) -> bool:
    """Recompute pane mode for a new terminal size; return True if mode changed."""
    ...

# app.py
changed = self._pane_manager.update_for_size(w, h)
```

### Tests (2)

- `test_pane_manager_method_renamed` — `hasattr(pm, 'update_for_size')` and
  `not hasattr(pm, 'on_resize')`.
- `test_app_calls_renamed_method` — patch `update_for_size`, fire flush,
  assert called.

---

## RZ-CL-L2 — Formalize `crosses_threshold` initial-state contract

### Problem

`resize_utils.py:30-32` says:

```
Initial-state note: passing old=0 always triggers for thresholds >= HYSTERESIS
```

Several widgets initialize `_last_resize_w = 0` and rely on this.
`CompletionOverlay` double-guards with `self._last_applied_w == 0` because
the contract is implicit. New widgets are likely to repeat the
double-guard or, worse, miss the initial trigger.

### Fix

Promote the contract from a docstring note to a tested invariant. Add a
`first_run` sentinel pattern + helper:

```python
# resize_utils.py
INITIAL_WIDTH = 0  # use this as the initial value for _last_resize_w
                    # to leverage crosses_threshold's first-run trigger

def initial_resize_state() -> int:
    """Return the canonical initial value for `_last_resize_w` fields.

    Widgets that do dead-band gating with `crosses_threshold` should
    initialize their `_last_resize_w` (or analogous) attribute via this
    helper. Currently returns 0 — `crosses_threshold` treats old=0 as
    "below" for any sane threshold, so the first real resize always
    triggers.
    """
    return INITIAL_WIDTH
```

Remove `_last_applied_w == 0` double-guard from `CompletionOverlay`.

```python
# completion_overlay.py — before
if self._last_applied_w == 0 or crosses_threshold(self._last_applied_w, w, THRESHOLD_COMP_NARROW):
    self.set_class(w < THRESHOLD_COMP_NARROW, "--narrow")

# after
if crosses_threshold(self._last_applied_w, w, THRESHOLD_COMP_NARROW):
    self.set_class(w < THRESHOLD_COMP_NARROW, "--narrow")
```

### Tests (2)

- `test_initial_state_helper_returns_zero` — assert
  `initial_resize_state() == 0`.
- `test_crosses_threshold_first_run_contract` — for each canonical
  threshold (40, 60, 80), assert
  `crosses_threshold(0, threshold + HYSTERESIS, threshold) is True` —
  this is the contract that lets initial=0 work.

---

## RZ-CL-L5 — Unify `on_resize` event type annotations

### Problem

Annotation styles vary:

| File | Annotation | Status |
|------|-----------|--------|
| `app.py` | `event: "events.Resize"` | ✓ already correct |
| `widgets/output_panel.py` | `event: Any` | needs fix |
| `widgets/inline_media.py` | `event: object` | needs fix |
| `widgets/nameplate.py` | `event: Any` | fixed by M2 |
| `widgets/media.py` | `event: Any` | needs fix |
| `widgets/prose.py` | `event: Any` | needs fix |
| `tool_blocks/_shared.py` | `event: Any` | needs fix |
| `tool_panel/_footer.py` | `event: object` | needs fix |
| `tool_panel/_actions.py` | `event: object` | needs fix |
| `tool_group.py` | `event: object` | needs fix |
| `widgets/overlays.py` (KeymapOverlay) | (no event param) | deferred → RZ-OV-M4 |
| `widgets/overlays.py` (HistorySearchOverlay) | (no event param) | deferred → RZ-OV-M5 |
| `tools_overlay.py` | (no event param) | fixed by M1 |
| `completion_overlay.py` | `event: events.Resize` | ✓ already correct |
| `completion_list.py` | `_event: object` | needs fix |
| `input/widget.py` | `event: events.Resize` | ✓ already correct |
| `drawbraille_overlay.py` | `event: Resize` | ✓ already correct (bare Resize import) |
| `widgets/renderers.py` | `event: events.Resize` | ✓ already correct |

Note: `pane_manager.py` is excluded — its `on_resize` is not a Textual
event handler and is renamed by M8 to `update_for_size`.

The canonical type is `textual.events.Resize`. `Any` and `object` lose
type-checker coverage; missing-event signatures break under
`Widget.on_resize` MRO conventions.

### Fix

Standardize on `event: "events.Resize"` (string-quoted to avoid runtime
imports for narrow-import modules) and add the `event` param everywhere
it is missing (parameter unused → `_event`).

```python
from textual import events

def on_resize(self, event: "events.Resize") -> None:
    ...
```

This is a search-and-replace cleanup with no behaviour change. Coordinate
ordering with RZ-OV-M4 and RZ-OV-M5 (which add the param while gating).

### Tests (2)

Both tests use an **AST walk** over `hermes_cli/tui/**/*.py` (same pattern
as `test_invariants.py`). They parse each file with `ast.parse`, find
`FunctionDef` nodes named `on_resize`, and inspect annotations directly from
the AST — no import or `inspect.get_annotations` needed. This avoids import
side-effects and works on any Python 3.11+ runtime. The `inspect.get_annotations(..., eval_str=False)` API is available (Python 3.10+) but
unnecessary for this approach.

- `test_no_handler_uses_any_or_object` — walk every `on_resize` defined in
  `hermes_cli/tui/**/*.py`, skip `pane_manager.py` (non-handler, renamed by
  M8). For each remaining handler, assert the first non-self parameter's
  annotation node is not a bare `Name("Any")` or `Name("object")`. Entries
  already deferred to RZ-OV-M4/M5 (KeymapOverlay, HistorySearchOverlay) are
  excluded from this gate until those specs land.
- `test_no_handler_missing_event_param` — same AST walk, assert each
  `on_resize` (excluding `pane_manager.py`) has at least one parameter
  besides `self` named `event` or `_event`.

---

## Implementation order

1. **RZ-CL-M8** (rename) first — pure rename, no dependents.
2. **RZ-CL-L2** (initial-state contract) — depends on no other; unblocks
   double-guard removal.
3. **RZ-CL-M1** (size source) — coordinate with RZ-OV specs landing.
4. **RZ-CL-M2** (nameplate constant) — independent.
5. **RZ-CL-L5** (annotations) — last; runs after every other resize spec
   so we don't churn signatures during their work.

---

## Test file layout

```python
# tests/tui/test_resize_cleanup.py

class TestSizeSourceUnified: ...        # 2 tests (M1; 3rd deferred until RZ-OV-M4/M5 land)
class TestNameplateDeltaConstant: ...   # 3 tests (M2)
class TestPaneManagerRename: ...        # 2 tests (M8)
class TestInitialStateContract: ...     # 2 tests (L2)
class TestEventTypeAnnotations: ...     # 2 tests (L5 — lint-style)
# Total: 11 tests (this file); 12th test lives in the RZ-OV spec
```

L5 tests are project-level lint gates (walk the AST), similar to existing
`test_invariants.py` patterns. They scan `hermes_cli/tui/**/*.py` for
`on_resize` definitions and assert the unified contract.
