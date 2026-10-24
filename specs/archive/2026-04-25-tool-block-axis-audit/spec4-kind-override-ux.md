# Tool Block — KIND Override UX Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool block axis audit H3, H4, M4, L6
**Test file:** `tests/tui/test_kind_override_ux.py`
**Estimated tests:** 14

---

## Summary

`t` (cycle render-as) silently no-ops mid-stream — user presses, nothing happens, no flash. The cycle includes both `None` (auto) and `TEXT` which both route to FallbackRenderer for typical content; UI shows two distinct states that produce identical pixels. Forced renders synthesize confidence=1.0 so the "low confidence disclosure" notice never appears for user overrides — no signal that the render is manual. Rapid cycle presses fire `_swap_renderer` on every press; flicker on slow terminals.

This spec gives `t` a feedback message in every no-op path, drops `TEXT` from the cycle, stamps user-forced renders with a separate flag the renderers can disclose, and debounces the action.

---

## KO-A — `action_cycle_kind` flashes on every no-op path

### Problem

`hermes_cli/tui/tool_panel/_actions.py:821-832` (inside `action_cycle_kind`):

```python
view = self._view_state or self._lookup_view_state()
if view is None:
    self._flash_header("no block focused", tone="warning")
    return
_RENDERABLE = {
    ToolCallState.COMPLETING,
    ToolCallState.DONE,
    ToolCallState.ERROR,
    ToolCallState.CANCELLED,
}
if view.state not in _RENDERABLE:
    return  # SILENT
```

`view.state == STREAMING` returns silently. User presses again, nothing. Reasonably concludes binding is broken.

### Fix

Replace silent return with phase-specific flash:

```python
if view.state not in _RENDERABLE:
    if view.state in (ToolCallState.STREAMING, ToolCallState.STARTED):
        self._flash_header("render-as: wait for completion", tone="warning")
    else:
        self._flash_header(f"render-as N/A (state={view.state.value})", tone="warning")
    return
```

`STREAMING`/`STARTED` get the actionable message; other unexpected states (PENDING, etc.) get a diagnostic message — better than silence.

### Tests (3)

- `test_cycle_kind_streaming_flashes` — view.state=STREAMING → flash with "wait for completion" + warning tone
- `test_cycle_kind_started_flashes` — view.state=STARTED → same flash
- `test_cycle_kind_pending_flashes_diagnostic` — view.state=PENDING → flash with state name

---

## KO-B — Drop `TEXT` from cycle

### Problem

`_actions.py:810-819` (inside `action_cycle_kind`):

```python
cycle: tuple["ResultKind | None", ...] = (
    None,
    ResultKind.CODE, ResultKind.JSON, ResultKind.DIFF,
    ResultKind.TABLE, ResultKind.LOG, ResultKind.SEARCH,
    ResultKind.TEXT,
)
```

`pick_renderer` routes both `None` (auto path → FallbackRenderer for low-confidence text) and `TEXT` override (the user_kind_override path explicitly short-circuits TEXT to FallbackRenderer, `body_renderers/__init__.py:164-168`) to the same renderer. User cycling sees `render as: text` → `render as: auto` → no visible delta.

### Fix

Remove TEXT from cycle:

```python
cycle = (None, CODE, JSON, DIFF, TABLE, LOG, SEARCH)
```

7 cycle stops, all visually distinct. Document inline:

```python
# TEXT intentionally absent: pick_renderer routes both None (auto)
# and TEXT (override) to FallbackRenderer for typical payloads, so
# the two stops produce identical output. Cycling lands user on a
# distinct renderer at every press.
```

### Tests (2)

- `test_cycle_does_not_include_text` — TEXT not in cycle tuple
- `test_cycle_full_loop_returns_to_none` — 7 presses from None → back to None

---

## KO-C — Forced renders stamp user-override flag for renderer disclosure

### Problem

`_actions.py:784-788` (inside `force_renderer`):

```python
if kind is not None:
    cls_result = ClassificationResult(kind=kind, confidence=1.0)
else:
    stamped = view.kind if view is not None else None
    cls_result = stamped or ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
```

Confidence=1.0 means renderers' `_low_confidence_disclosed` path (`body_renderers/__init__.py:185-188`) never fires. User has no visible signal that "this render is manual".

### Fix

Stamp a separate flag on the synthesized cls_result *and* on the cls_eff in `pick_renderer`. Both
use `object.__setattr__` — the same established pattern already in use for `_low_confidence_disclosed`
at `body_renderers/__init__.py:199`. `ClassificationResult` is `frozen=True`; `object.__setattr__`
bypasses the freeze for post-construction annotation. `_user_forced` is intentionally not a declared
field — it is an ephemeral render-time annotation, not part of the classification contract.

```python
# In force_renderer — after ClassificationResult(...) construction:
if kind is not None:
    cls_result = ClassificationResult(kind=kind, confidence=1.0)
    object.__setattr__(cls_result, "_user_forced", True)
```

```python
# In pick_renderer — user_kind_override branch (body_renderers/__init__.py:159-180):
if user_kind_override is not None:
    cls_eff = ClassificationResult(kind=user_kind_override, confidence=1.0)
    object.__setattr__(cls_eff, "_user_forced", True)
    # ... rest unchanged
```

The caption text (consistent throughout):

```
  rendering as JSON (manual override — press t to cycle)
```

(Two leading spaces for TUI indent; no "t-t-t to clear" — cycle depth to None varies by position.)

Add a helper in `_grammar.py`:

```python
def user_forced_caption(kind: ResultKind) -> Text:
    return Text(
        f"  rendering as {kind.value} (manual override — press t to cycle)",
        style=f"dim italic {SkinColors.default().muted}",
    )
```

#### Caption injection — template method pattern

`BodyRenderer.build_widget` is non-abstract and overridden by 8 subclasses. There are two widget
paths: `CopyableRichLog` (base default, `ShellOutputRenderer`) and `BodyFrame`
(`CodeRenderer`, `JsonRenderer`, `DiffRenderer`, `TableRenderer`, `LogRenderer`, `SearchRenderer`).
The injection approach differs per path.

Add a base-class helper that returns the caption renderable or `None`:

```python
# base.py — add helper
def _user_forced_caption_renderable(self) -> "Text | None":
    if not getattr(self.cls_result, "_user_forced", False):
        return None
    from hermes_cli.tui.body_renderers._grammar import user_forced_caption
    return user_forced_caption(self.cls_result.kind)
```

**CopyableRichLog path** (base default `build_widget`, also `ShellOutputRenderer`):

```python
# base.py — updated default build_widget
def build_widget(self, density=None):
    from hermes_cli.tui.widgets import CopyableRichLog
    rl = CopyableRichLog(highlight=False, markup=False)
    caption = self._user_forced_caption_renderable()
    if caption is not None:
        rl.write(caption)
    rl.write(self.build())
    return rl
```

**BodyFrame path** (`CodeRenderer`, `JsonRenderer`, `DiffRenderer`, `TableRenderer`,
`LogRenderer`, `SearchRenderer`): wrap the body renderable in a `rich.console.Group` with the
caption prepended:

```python
# Pattern for each BodyFrame-returning build_widget:
from rich.console import Group
caption = self._user_forced_caption_renderable()
body = syntax  # or table, diff, etc.
if caption is not None:
    body = Group(caption, body)
return BodyFrame(header=header, body=body, ...)
```

`SearchRenderer.build_widget` uses `BodyFrame` with either a `CopyableRichLog` (≤100 hits) or
`VirtualSearchList` (>100 hits) as body. For the CopyableRichLog branch apply the write pattern;
for the VirtualSearchList branch skip the caption (caption on a virtualised list is not
supported in this spec).

`EmptyStateRenderer` is out of scope: `EMPTY` is absent from the KO-B cycle, so forced rendering
to EMPTY is unreachable.

### Tests (5)

- `test_force_renderer_stamps_user_forced` — `panel.force_renderer(CODE)` → spy on
  `object.__setattr__` (or patch `ClassificationResult.__init__` to capture instance) →
  confirm `_user_forced=True` was set on the resulting cls_result
- `test_pick_renderer_override_stamps_user_forced` — call `pick_renderer(phase=DONE,
  density=STANDARD, user_kind_override=ResultKind.CODE)` with a matching payload → patch
  `object.__setattr__` as spy → confirm it was called with attribute `"_user_forced"` and value
  `True` on the synthesized cls_eff
- `test_user_forced_caption_renders` — instantiate `FallbackRenderer` with `cls_result`
  having `_user_forced=True`; call `build_widget()`; assert resulting `CopyableRichLog`
  content contains `"manual override"`. Note: SearchRenderer caption applies only to the
  ≤100-hit branch (CopyableRichLog); VirtualSearchList (>100 hits) skips caption — this
  distinction is not tested here (it's a SearchRenderer-specific unit test concern)
- `test_user_forced_caption_absent_for_classifier_render` — same setup but `_user_forced` not
  set (normal cls_result) → `build_widget()` output does not contain `"manual override"`
- `test_user_forced_caption_clears_on_cycle_back_to_none` — `panel.force_renderer(None)`
  (cycle back to auto) → spy confirms `_user_forced` is NOT set on the cls_result passed to
  `_swap_renderer` (or verify caption absent from next rendered widget)

---

## KO-D — Debounce `action_cycle_kind`

### Problem

Rapid `t` presses each fire `force_renderer` → `_swap_renderer` → body widget rebuild. Slow terminals flicker.

### Fix

150ms debounce on `action_cycle_kind`. Add `import time` to `_actions.py` module-level imports
(`time` is not currently imported there). Then:

```python
def action_cycle_kind(self) -> None:
    now = time.monotonic()
    last = getattr(self, "_cycle_kind_last_fired", 0.0)
    if now - last < 0.15:
        return
    self._cycle_kind_last_fired = now
    # ... existing logic
```

Debounce is silent (no flash) — debounce window is shorter than user perception; absence of action is correct. The `getattr(..., 0.0)` default handles the first call without needing explicit `__init__` init, but adding `_cycle_kind_last_fired: float = 0.0` to `ToolPanel.__init__` is preferred for readability.

All timing tests control `time.monotonic` via
`unittest.mock.patch("hermes_cli.tui.tool_panel._actions.time")` (the `time` module added as a
module-level import in `_actions.py` as part of this spec). The mock returns a sequence of values
via `mock_time.monotonic.side_effect = [t0, t1, ...]`.

### Tests (4)

- `test_cycle_debounce_suppresses_rapid_call` — patch `time.monotonic` to return `[0.0, 0.05]`;
  call `action_cycle_kind()` twice; assert `force_renderer` called exactly once
- `test_cycle_debounce_allows_call_after_window` — patch to return `[0.0, 0.2]`; call twice;
  assert `force_renderer` called twice
- `test_cycle_debounce_initial_call_fires` — patch `time.monotonic` to return `[0.2]`;
  `_cycle_kind_last_fired` starts at `0.0`; `0.2 − 0.0 = 0.2 ≥ 0.15` so the call is not
  suppressed; assert `force_renderer` called once
- `test_cycle_debounce_does_not_block_other_actions` — debounce attribute is `_cycle_kind_last_fired`
  on `action_cycle_kind` only; invoking `action_copy_output` immediately after a debounced
  `action_cycle_kind` is unaffected (separate action, no shared timestamp)

---

## Implementation order

1. **KO-B** first — pure data change, no behavior risk
2. **KO-A** second — adds flashes, no logic change
3. **KO-D** third — independent, low risk
4. **KO-C** last — touches renderer base class; depends on cls_result flag conventions being stable

---

## Test file layout

```python
# tests/tui/test_kind_override_ux.py

class TestCycleNoOpFeedback: ...     # 3 tests (KO-A)
class TestCycleStops: ...            # 2 tests (KO-B)
class TestUserForcedDisclosure: ...  # 5 tests (KO-C)
class TestCycleDebounce: ...         # 4 tests (KO-D)
# Total: 14 tests
```

KO-A/KO-D tests use `_FakeViewState`-backed ToolPanel (existing `tests/tui/test_kind_override.py`
fixture). KO-B is pure tuple introspection. KO-C caption tests use a direct renderer instantiation
pattern — no Textual app mount required:

```python
from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload

cls_result = ClassificationResult(kind=ResultKind.CODE, confidence=1.0)
object.__setattr__(cls_result, "_user_forced", True)
renderer = FallbackRenderer(payload=make_payload(), cls_result=cls_result)
widget = renderer.build_widget()
# Assert widget (CopyableRichLog) content contains "manual override"
```

`make_payload()` returns a minimal `ToolPayload` with `output_raw=""` and required fields.
