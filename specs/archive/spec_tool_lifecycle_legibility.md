# Tool Call — Lifecycle Legibility Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit H1, H2, H3, H4, M3, M4 (silent state→view transitions)
**Test file:** `tests/tui/test_lifecycle_legibility.py`
**Estimated tests:** ~35

---

## Summary

The tool-call state machine mutates view state silently across six transitions
that the user perceives as "the system did something invisible." This spec
makes each transition legible without adding noise: a transient phase chip in
the header, a flash on density tier change, an error semantic marker distinct
from HERO promotion, a kind-override badge, a state badge during adoption, and
a "finalizing" hint while COMPLETING is in flight.

Scope is **header / phase signalling only**. Density resolver internals,
renderer registry, and skin contract are out of scope (covered by separate
specs).

---

## Architecture context

All source paths below are **target paths** — modules to be created as part of
this feature work on the `feat/textual-migration` branch. Existing files
referenced are:

| Existing file | Role |
|---|---|
| `hermes_cli/tui/tool_blocks.py` | `StreamingToolBlock`; **converted to package** as part of this work (see note) |
| `hermes_cli/tui/widgets.py` | `HintBar`, `StatusBar`, `FlashMessage`, `KindOverrideChanged`, `KindOverrideChip` |

> **`tool_blocks` package conversion:** `tool_blocks.py` is renamed to
> `tool_blocks/__init__.py`, enabling the `_header.py` sub-module. All existing
> `import hermes_cli.tui.tool_blocks` and `from hermes_cli.tui.tool_blocks import X`
> statements remain valid unchanged.

New modules introduced by this spec:

| New path | Contents |
|---|---|
| `hermes_cli/tui/tool_panel/` | Package; `_core.py` (panel base + `set_axis`), `density.py` (resolver) |
| `hermes_cli/tui/services/tools.py` | Tool-call service; state machine; `complete_tool_call()`; `ToolCallView` |
| `hermes_cli/tui/body_renderers/__init__.py` | Renderer registry; `pick_renderer()`; `RendererKind` enum |
| `hermes_cli/tui/tool_blocks/__init__.py` | Renamed from `tool_blocks.py`; `StreamingToolBlock` |
| `hermes_cli/tui/tool_blocks/_header.py` | New sub-module; `ToolCallHeader` widget |

### Shared types

`ToolCallState` enum (defined in `hermes_cli/tui/services/tools.py`):

```python
class ToolCallState(str, Enum):
    PENDING    = "pending"
    GENERATED  = "generated"
    STARTED    = "started"
    STREAMING  = "streaming"
    COMPLETING = "completing"
    DONE       = "done"
    ERROR      = "error"
    CANCELLED  = "cancelled"
```

`ToolCallView` dataclass (defined in `hermes_cli/tui/services/tools.py`).
Per-block view-model object; not a Textual widget. The panel writes
`density_reason` after every `resolve()` call so `ToolCallHeader` can read
the density context without querying the DOM.

```python
@dataclass
class ToolCallView:
    state: ToolCallState = ToolCallState.PENDING
    completing_started_at: float | None = None
    user_kind_override: RendererKind | None = None
    density_reason: Literal["auto", "user", "error_override", "initial"] | None = None
    # ... additional fields defined by the full view-model spec
```

`DensityTier` enum (defined in `hermes_cli/tui/tool_panel/density.py`):

```python
class DensityTier(str, Enum):
    DEFAULT = "default"
    HERO    = "hero"
    COMPACT = "compact"
    TRACE   = "trace"
```

`DensityResult` dataclass (defined in `hermes_cli/tui/tool_panel/density.py`).
`@dataclass` with `eq=True` (the default) generates `__eq__` over **all fields**,
meaning two `DensityResult` instances with the same `tier` but different `reason`
are **not equal**. Whole-object comparison therefore unintentionally gates on
`reason` equality. Implementers must compare `.tier` directly:
`result.tier != _last_density_result.tier`.

```python
@dataclass
class DensityResult:
    tier: DensityTier
    reason: Literal["auto", "user", "error_override", "initial"]
```

`RendererKind` enum (defined in `hermes_cli/tui/body_renderers/__init__.py`).
Definition order (first to last) for this spec's test scope: DIFF, CODE, PLAIN.
Exact full list defined in the body_renderers spec; tests pin to this order.

```python
class RendererKind(str, Enum):
    DIFF  = "diff"
    CODE  = "code"
    PLAIN = "plain"
    # ... additional members per body_renderers spec
```

Cycle order for `user_kind_override` wraps: last kind → first kind (PLAIN → DIFF).
When `user_kind_override is None`, the first kind is DIFF.
`pick_renderer()` accepts `kind: RendererKind | None`; when `None`, runs
auto-classification and returns the selected `RendererKind`.

`set_axis(panel, axis: str, value)` — internal helper in
`hermes_cli/tui/tool_panel/_core.py`. Signature:
`set_axis(panel: ToolPanel, axis: str, value: object) -> None`.

`FlashMessage` — `Message` subclass at module level in `widgets.py`.
Handler name: `on_flash_message`. Bubbles up to `HintBar`.

```python
class FlashMessage(Message):
    def __init__(self, text: str, duration: float = 1.0) -> None:
        super().__init__()
        self.text = text
        self.duration = duration
```

`KindOverrideChanged` — `Message` subclass at **module level** in `widgets.py`.
Handler name: `on_kind_override_changed` (no widget prefix). Bubbles up from
`StreamingToolBlock` to `HintBar`.

```python
class KindOverrideChanged(Message):
    def __init__(
        self,
        override: RendererKind | None,
        cycle_callback: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.override = override
        self.cycle_callback = cycle_callback
```

`HintBar` mounts one `KindOverrideChip` instance in `compose()`:

```python
def compose(self) -> ComposeResult:
    yield KindOverrideChip(hintbar=self)
    # ... other HintBar children ...
```

The chip is stored as `self._kind_chip` in `on_mount`:
```python
def on_mount(self) -> None:
    self._kind_chip = self.query_one(KindOverrideChip)
    self._kind_chip.display = False
```

`HintBar.on_kind_override_changed` stores `event.cycle_callback` in
`self._cycle_kind: Callable[[], None] | None` and shows/hides the chip.
When `override is None`, both are cleared. `HintBar` also exposes:

```python
def clear_kind_override(self) -> None:
    self._cycle_kind = None
    self._kind_chip.display = False
```

Called directly from `StreamingToolBlock.on_unmount` since `post_message` is
unavailable after the message loop closes.

`KindOverrideChip` — `Static` subclass in `widgets.py`. `hintbar` injected at
construction:

```python
class KindOverrideChip(Static, can_focus=False):
    def __init__(self, hintbar: "HintBar") -> None:
        super().__init__()
        self._hintbar: HintBar = hintbar

    def on_click(self, event: events.Click) -> None:
        if self._hintbar._cycle_kind is not None:
            self._hintbar._cycle_kind()
```

`SM-HIGH-02` — ID-backfill regression guard: on GENERATED→STARTED adoption,
the block's DOM `id` is rewritten from the provisional streaming ID to the
canonical tool-call ID, and all view-model references are rewritten atomically.
Visual-only changes must not alter `id`.

---

## Header slot layout

Header tail ordered slots (left → right):

```
[icon] [phase-chip] [⚠-glyph] [label …] [spinner] [finalizing-chip] [exit-code-chip]
```

- **icon**: always present.
- **phase-chip**: LL-6; `self._phase_chip: Static`.
- **⚠-glyph**: LL-3; shown when `view.state == ERROR AND view.density_reason == "error_override"`.
- **spinner**: existing; STREAMING only.
- **finalizing-chip**: LL-2/LL-6; `self._finalizing_chip: Static` (distinct from `_phase_chip`).
- **exit-code-chip**: existing; non-zero exit code only.

`ToolCallHeader` receives its view model and state changes through a dedicated
method (see LL-6). It does not query the DOM for density data — it reads
`view.density_reason` directly.

`ToolCallHeader` constructor and chip setup:

```python
class ToolCallHeader(Widget):
    def __init__(self, view: ToolCallView) -> None:
        super().__init__()
        self._view: ToolCallView = view
        self._phase_chip_timer: Timer | None = None
        self._completing_chip_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield Static("", classes="phase-chip")    # hidden by default
        # ... icon, glyph, label, spinner slots ...
        yield Static("", classes="finalizing-chip")  # hidden by default

    def on_mount(self) -> None:
        self._phase_chip = self.query_one(".phase-chip", Static)
        self._finalizing_chip = self.query_one(".finalizing-chip", Static)
        self._phase_chip.display = False
        self._finalizing_chip.display = False
```

### Text formatting convention

| Location | Format | Examples |
|----------|--------|---------|
| HintBar flash (no icon) | bare lowercase | `"started"`, `"no override"` |
| HintBar flash (with icon) | `"{icon} {phrase}"` | `"★ hero view"`, `"▤ compact view"` |
| HintBar flash (with detail) | `"noun: value"` | `"kind: auto (diff)"` |
| Transient chip text | `[dim]…verb[/dim]` | `"[dim]…starting[/dim]"` |
| Terminal chip text | `[dim]noun[/dim]` | `"[dim]cancelled[/dim]"` |

---

## LL-1 — Density tier transitions invisible

### Problem

`DensityResolver` auto-promotes/demotes silently; layout shifts with no signal.

### Fix

`DensityResolver.resolve()` returns `DensityResult`. Panel stores
`_last_density_result: DensityResult | None = None`. After each call, panel
also writes `view.density_reason = result.reason` (for LL-3 header access).

Suppress rules (first matching rule wins):
1. `_last_density_result is None` → no flash (initial resolve).
2. `result.tier == _last_density_result.tier` → no flash. Applies to all tiers
   (COMPACT→COMPACT, HERO→HERO, TRACE→TRACE, DEFAULT→DEFAULT all suppressed).
3. `result.reason != "auto"` → no flash (user, error_override, initial on
   non-first call).
4. Otherwise → flash.

Flash text by target tier:

| Target tier | Flash text |
|-------------|-----------|
| HERO | `"★ hero view"` |
| COMPACT | `"▤ compact view"` |
| TRACE | `"≡ trace view"` |
| DEFAULT | `"default view"` (no icon) |

### Behavior table

| Old tier | New tier | Reason | Flash? |
|----------|----------|--------|--------|
| None | DEFAULT | initial | no — rule 1 |
| DEFAULT | HERO | auto | yes — `"★ hero view"` |
| DEFAULT | HERO | user | no — rule 3 |
| HERO | DEFAULT | error_override | no — rule 3 (LL-3 glyph) |
| HERO | DEFAULT | auto | yes — `"default view"` |
| DEFAULT | COMPACT | auto | yes — `"▤ compact view"` |
| COMPACT | DEFAULT | auto | yes — `"default view"` |
| DEFAULT | DEFAULT | auto | no — rule 2 |
| COMPACT | COMPACT | auto | no — rule 2 |
| HERO | HERO | auto | no — rule 2 |
| TRACE | TRACE | auto | no — rule 2 |
| DEFAULT | TRACE | auto | yes — `"≡ trace view"` |
| DEFAULT | TRACE | user | no — rule 3 |
| COMPACT | TRACE | auto | yes — `"≡ trace view"` |
| TRACE | DEFAULT | auto | yes — `"default view"` |
| COMPACT | HERO | auto | yes — `"★ hero view"` |
| HERO | COMPACT | auto | yes — `"▤ compact view"` |
| TRACE | COMPACT | auto | yes — `"▤ compact view"` |
| TRACE | HERO | auto | yes — `"★ hero view"` |
| HERO | TRACE | auto | yes — `"≡ trace view"` |

### Tests (6)

- `test_auto_promote_to_hero_flashes`
- `test_auto_demote_to_compact_flashes`
- `test_initial_mount_no_flash`
- `test_user_initiated_change_no_flash`
- `test_error_override_no_flash`
- `test_repeated_same_tier_no_flash` — parametrize: DEFAULT, COMPACT, HERO, TRACE

---

## LL-2 — COMPLETING phase has no visual footprint

### Fix

Add `view.completing_started_at: float | None`:
- Set to `time.monotonic()` by the **service** (`complete_tool_call()`) before
  handing the updated view to `StreamingToolBlock.set_state(COMPLETING)`.
  `ToolCallHeader` never writes this field.
- Cleared on DONE / ERROR / CANCELLED.

LL-6 gate (in `_header.py`; `time` imported there):

```python
if view.completing_started_at is None:
    return
elapsed = time.monotonic() - view.completing_started_at
# Timer delay of 0.251s ensures elapsed > 0.250 when deferred callback fires.
# Do not change either value independently.
show_chip = elapsed > 0.250
```

Mock: `hermes_cli.tui.tool_blocks._header.time.monotonic`.

### Tests (5)

- `test_completing_under_250ms_no_chip` — `view.completing_started_at = 1000.0`;
  mock `time.monotonic` returns `1000.249`; assert chip hidden.
- `test_completing_over_250ms_shows_chip` — same anchor; mock returns `1000.251`;
  assert chip shown.
- `test_chip_removed_on_done`
- `test_chip_removed_on_error`
- `test_chip_removed_on_cancelled`

---

## LL-3 — Error expansion looks identical to HERO promotion

### Fix

`ToolCallHeader` renders the `⚠-glyph` slot when
`view.state == ToolCallState.ERROR AND view.density_reason == "error_override"`.
Data source is `view.density_reason` (set by panel after each `resolve()` call;
no DOM query needed).

Panel adds `error-expanded` CSS class to the tool block widget under the same
condition. Class applies `border-left: solid $error;` (Textual CSS — no pixel
width prefix).

### Tests (4)

- `test_error_state_adds_error_expanded_class`
- `test_error_glyph_shown_when_density_reason_is_error_override` — set
  `view.state = ERROR`, `view.density_reason = "error_override"`; assert glyph visible.
- `test_non_error_default_no_marker` — auto-promoted HERO: no `⚠`, no class
- `test_user_promoted_default_no_error_marker`

---

## LL-4 — User kind override silent and irreversible

### Fix

**`_do_cycle_kind` method** on `StreamingToolBlock` (the cycle callback):

```python
def _do_cycle_kind(self) -> None:
    kinds = list(RendererKind)
    if self._view.user_kind_override is None:
        # None → first kind (DIFF in definition order)
        next_kind = kinds[0]
    else:
        idx = kinds.index(self._view.user_kind_override)
        next_kind = kinds[(idx + 1) % len(kinds)]
    self._view.user_kind_override = next_kind
    if self.is_attached:
        self.post_message(KindOverrideChanged(
            override=next_kind,
            cycle_callback=self._do_cycle_kind,
        ))
```

**Bindings** (in `StreamingToolBlock.BINDINGS`):

```python
BINDINGS = [
    Binding("t", "cycle_kind", "Cycle renderer kind"),
    Binding("shift+t,T", "kind_revert", "Revert to auto kind"),
    # "T" alias for xterm without kitty protocol
]
```

`action_cycle_kind` calls `self._do_cycle_kind()`.

`action_kind_revert` branches on whether an override was active:
- **Override was active:** clears `user_kind_override`, calls
  `pick_renderer(kind=None)` → `result_kind`, posts
  `KindOverrideChanged(override=None, cycle_callback=None)`, flashes
  `"kind: auto ({result_kind.value.lower()})"`.
- **No override:** skips `pick_renderer` and `KindOverrideChanged`; flashes
  `"no override"` only.

**4a. Display.** `HintBar` owns one `KindOverrideChip(hintbar=self)`. On
`on_kind_override_changed`: `chip.display = override is not None`; update text;
store `event.cycle_callback` in `self._cycle_kind`.

Chip text: `[t:{kind.value.lower()}]`.

**Unmount.** `StreamingToolBlock.on_unmount` calls
`self.app.query_one(HintBar).clear_kind_override()` directly (inside
`try/except NoMatches` — see LL-5 `on_unmount` for the full implementation).

### Behavior table

| user_kind_override | Chip | `t` / `_do_cycle_kind` | `Shift+T`/`T` |
|--------------------|------|----------------------|---------------|
| None | hidden | set to DIFF | flash `"no override"` |
| DIFF | `[t:diff]` | advance to CODE | clear; flash `"kind: auto (…)"` |
| CODE | `[t:code]` | advance to PLAIN | clear; flash `"kind: auto (…)"` |
| PLAIN (last) | `[t:plain]` | wrap to DIFF | clear; flash `"kind: auto (…)"` |

### Tests (7)

- `test_override_chip_appears`
- `test_override_chip_absent_when_none`
- `test_shift_t_clears_override`
- `test_shift_t_reruns_classifier`
- `test_shift_t_flashes_auto_kind` — flash uses classifier result kind
- `test_shift_t_no_op_flash`
- `test_chip_click_cycles_kind`

---

## LL-5 — Adoption transition (GENERATED→STARTED) invisible

### Fix

On GENERATED → STARTED adoption (guarded by `_was_generated is True`):

```python
if self.is_attached:
    self.post_message(FlashMessage("started", duration=1.2))
self.add_class("adopted")
self._remove_adopted_timer = self.set_timer(0.6, self._remove_adopted)
```

```python
# Method on StreamingToolBlock:
def _remove_adopted(self) -> None:
    if self.is_attached:
        self.remove_class("adopted")
    self._remove_adopted_timer = None
```

Timer field: `_remove_adopted_timer: Timer | None = None`.

CSS (Textual syntax, no transition):
```css
.adopted {
    border-left: solid $accent;
}
```

`_was_generated: bool = False` — set `True` on GENERATED entry; reset `False`
on DONE / ERROR / CANCELLED.

```python
def on_unmount(self) -> None:
    if self._remove_adopted_timer is not None:
        self._remove_adopted_timer.stop()
    try:
        self.app.query_one(HintBar).clear_kind_override()
    except NoMatches:
        pass
```

### Tests (5)

- `test_adoption_flashes_started`
- `test_direct_started_no_flash`
- `test_adopted_class_added_then_removed` — mock `set_timer`; capture
  `_remove_adopted`; call it; assert `"adopted" not in block.classes`.
- `test_adoption_id_backfill_unchanged` — SM-HIGH-02 regression: set up block
  with provisional `id="stream-tmp-42"`, trigger adoption, assert
  `block.id == "tool-call-7"` (the canonical ID); assert `"adopted" in block.classes`
  at the same time (visual change did not interfere with ID rewrite).
- `test_block_reuse_flashes_again` — block reaches DONE (`_was_generated` reset
  to `False`), re-enters GENERATED (`_was_generated = True`), transitions to
  STARTED; assert flash fires.

---

## LL-6 — PHASE has no first-class header display

### Fix

`ToolCallHeader.set_state(new_state: ToolCallState)` is the entry point called
by `StreamingToolBlock` whenever state transitions. It handles exit logic for
the previous state (timer cancellation), then entry logic for the new state
(timer start, chip update), and calls `_render_phase_chip()` to apply the
mapping. This explicit call protocol avoids a reactive dependency on a mutable
dataclass.

Two chip widgets mounted in `compose()`, initialized hidden in `on_mount()`:
`self._phase_chip` and `self._finalizing_chip` (see Header slot layout).

Timer coupling note: `set_timer(0.251, ...)` is set 1ms above the 0.250
threshold to guarantee `elapsed > 0.250` when the callback fires. Do not
change either value independently.

`_render_phase_chip()` guards `if not self.is_attached: return` at entry.

State → chip mapping:

| State | `_phase_chip` | `_finalizing_chip` | Notes |
|-------|--------------|-------------------|-------|
| PENDING | hidden | hidden | |
| GENERATED | hidden | hidden | |
| STARTED | `[dim]…starting[/dim]` | hidden | 800ms timer in `_phase_chip_timer`; cancel on exit |
| STREAMING | hidden | hidden | spinner is the signal |
| COMPLETING | hidden | `[dim]…finalizing[/dim]` if elapsed>250ms | both hidden at ≤250ms |
| DONE | hidden | hidden | |
| ERROR | hidden | hidden | LL-3 `⚠-glyph` in separate slot |
| CANCELLED | `[dim]cancelled[/dim]` (persistent) | hidden | no timer |

`set_state` implementation sketch:

```python
def set_state(self, new_state: ToolCallState) -> None:
    # Exit logic for previous state
    if self._view.state == ToolCallState.STARTED:
        if self._phase_chip_timer is not None:
            self._phase_chip_timer.stop()
            self._phase_chip_timer = None
    elif self._view.state == ToolCallState.COMPLETING:
        if self._completing_chip_timer is not None:
            self._completing_chip_timer.stop()
            self._completing_chip_timer = None
        self._finalizing_chip.display = False

    self._view.state = new_state

    # Entry logic for new state
    if new_state == ToolCallState.STARTED:
        self._phase_chip_timer = self.set_timer(0.8, self._clear_phase_chip)
    elif new_state == ToolCallState.COMPLETING:
        # 0.251 guarantees elapsed > 0.250 when callback fires
        self._completing_chip_timer = self.set_timer(0.251, self._render_phase_chip)

    self._render_phase_chip()
```

`_clear_phase_chip`:
```python
def _clear_phase_chip(self) -> None:
    if self.is_attached:
        self._phase_chip.display = False
    self._phase_chip_timer = None
```

`_render_phase_chip` (COMPLETING excerpt):
```python
def _render_phase_chip(self) -> None:
    if not self.is_attached:
        return
    state = self._view.state
    # STARTED
    if state == ToolCallState.STARTED:
        self._phase_chip.display = True
        self._phase_chip.update("[dim]…starting[/dim]")
    # COMPLETING
    elif state == ToolCallState.COMPLETING:
        self._phase_chip.display = False  # hide any lingering STARTED chip
        if self._view.completing_started_at is None:
            return
        elapsed = time.monotonic() - self._view.completing_started_at
        self._finalizing_chip.display = elapsed > 0.250
        if self._finalizing_chip.display:
            self._finalizing_chip.update("[dim]…finalizing[/dim]")
    # CANCELLED
    elif state == ToolCallState.CANCELLED:
        self._phase_chip.display = True
        self._phase_chip.update("[dim]cancelled[/dim]")
    # All others: hide both
    else:
        self._phase_chip.display = False
        self._finalizing_chip.display = False
```

`on_unmount`:
```python
def on_unmount(self) -> None:
    if self._phase_chip_timer is not None:
        self._phase_chip_timer.stop()
    if self._completing_chip_timer is not None:
        self._completing_chip_timer.stop()
```

### Tests (8)

- `test_pending_no_phase_chip`
- `test_started_chip_visible_then_hidden` — call `header.set_state(STARTED)`;
  assert `header._phase_chip.display is True`; call `header._clear_phase_chip()`;
  assert `header._phase_chip.display is False`.
- `test_started_then_completing_phase_chip_hidden` — call
  `header.set_state(STARTED)`; assert `_phase_chip.display is True`; then call
  `header.set_state(COMPLETING)`; assert `_phase_chip.display is False`.
- `test_streaming_no_phase_chip`
- `test_completing_chip_present` — set `view.completing_started_at = 1000.0`;
  mock `hermes_cli.tui.tool_blocks._header.time.monotonic` to return `1000.251`;
  call `header._render_phase_chip()`; assert `header._finalizing_chip.display is True`,
  `"…finalizing" in str(header._finalizing_chip.content)`,
  `header._phase_chip.display is False`.
- `test_done_no_phase_chip`
- `test_cancelled_chip_persistent`
- `test_error_no_phase_chip_glyph_only`

---

## Implementation order

1. **Base types**: new classes in **existing `widgets.py`** (`FlashMessage`,
   `KindOverrideChanged`, `KindOverrideChip`); new modules for
   `DensityResult` / `DensityTier` (`density.py`), `RendererKind`
   (`body_renderers/__init__.py`), `ToolCallState` / `ToolCallView`
   (`services/tools.py`).
2. **LL-3** — validates `error_override` reason; writes `view.density_reason`.
3. **LL-1** — depends on LL-3's resolver and `_last_density_result`.
4. **LL-2** — adds `completing_started_at`; must precede LL-6 COMPLETING wiring.
5. **LL-6** — chip slots, `set_state()`, `_render_phase_chip()`; reads LL-2 field.
6. **LL-5** — independent (CSS class + timer + `FlashMessage`).
7. **LL-4** — independent (`_do_cycle_kind` + `KindOverrideChip` + bindings).

---

## Failure behaviour

- `post_message`: guard `if self.is_attached:`. Does not raise when not running.
- Direct `HintBar` calls from `on_unmount`: wrap in `try/except NoMatches`.
- CSS class ops: if they raise, catch and log at `WARNING`; don't roll back.
- `set_timer` callbacks: guard `if not self.is_attached: return` at entry.
- Timer `stop()`: guard `if self._{field} is not None:` before calling.
- `completing_started_at` reads: guard `if ... is None: return` before arithmetic.
- Density resolver errors: propagate normally.

---

## CSS class convention

Plain lowercase, no prefix: `error-expanded`, `adopted`.

---

## Test file layout

```python
# tests/tui/test_lifecycle_legibility.py

class TestLL1DensityFlash: ...      # 6 tests
class TestLL2CompletingChip: ...    # 5 tests
class TestLL3ErrorMarker: ...       # 4 tests
class TestLL4KindOverride: ...      # 7 tests
class TestLL5Adoption: ...          # 5 tests
class TestLL6PhaseChip: ...         # 8 tests
# Total: 35 tests
```
