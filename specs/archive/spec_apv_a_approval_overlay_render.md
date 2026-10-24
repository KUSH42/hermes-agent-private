# Approval Overlay — Render Pipeline Spec (APV-A)

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-APV-1 (approval overlay never paints)
**Test file:** `tests/tui/test_approval_overlay_render.py`
**Estimated tests:** ~14

---

## Summary

The Textual approval overlay has never visibly rendered for the user. The state pipeline is fully wired (`cli.py:12584` sets `approval_state` via `call_from_thread` → `watch_approval_state` → `services/watchers.py:588 on_approval_state` → `InterruptOverlay.present(payload, replace=True)` → `_activate` → `_render_current`), and the status bar and spinner correctly reflect the approval-pending state ("— waiting for approval (Xs)" + `phase="overlay"` hints "↑↓ navigate · Enter confirm · Esc close"), so the reactive lands. But the overlay box itself never paints. The fault is in the rendering / layout / push_modal chain inside `InterruptOverlay`, not the state pipeline.

This spec (a) adds a deterministic integration test that mounts the app, sets `approval_state`, and asserts the overlay is on-screen and focused — this test currently fails; (b) instruments `_activate` with structured logging so the actual failure surface is visible in `~/.hermes/logs/`; (c) applies the three most-likely fixes identified in the audit and validates each independently. The end-state is: setting `approval_state = ChoiceOverlayState(...)` consistently paints a visible, focusable, dismissible `InterruptOverlay` showing the question, diff (if any), and choice row.

---

## APV-A-1 — Add structured failure logging in `_activate`

### Problem

`InterruptOverlay._activate` (`hermes_cli/tui/overlays/interrupt.py:404`) wraps the entire render path in a single `except Exception: _log.exception(...)` and silently tears down on any failure. Three sub-steps can fail independently (focus capture, `push_modal`, `_render_current`), but the log emits only on the outer `_render_current` raise. If `push_modal` fails or `_capture_focus_caller` raises, we get no signal.

Additionally, there is no log entry on the *success* path, so during diagnosis we cannot tell whether `_activate` ran at all vs. ran-and-vanished.

```python
# interrupt.py:471
try:
    self._render_current()
except Exception:
    _log.exception("InterruptOverlay._activate: _render_current raised — tearing down")
```

### Fix

Replace the single try/except with three labeled try/except blocks, each with a structured `_log.warning(..., exc_info=True)`. Add an INFO-level entry at the top of `_activate` and at the end of the success path, both including `kind`, `urgency`, `payload.title[:60]`, and the result of `self.is_mounted`/`self.display`/`self.styles.display`.

```python
def _activate(self, payload: "InterruptPayload") -> None:
    _log.info(
        "InterruptOverlay._activate: enter kind=%s urgency=%s title=%r mounted=%s",
        payload.kind, payload.urgency, (payload.title or "")[:60], self.is_mounted,
    )
    self._current_payload = payload
    # ... existing countdown setup ...

    try:
        self._capture_focus_caller()
    except Exception:
        _log.warning("InterruptOverlay._activate: _capture_focus_caller failed", exc_info=True)

    # M-OV2-1 preserved-focus restoration unchanged

    self.add_class("--visible")
    self.display = True
    for urg_cls in _URGENCY_CLASSES.values():
        self.remove_class(urg_cls)
    self.add_class(_URGENCY_CLASSES.get(payload.urgency, "--urgency-info"))

    # border-title block unchanged

    self.current_kind = payload.kind

    if not self._modal_registered:
        try:
            self.app.push_modal(self)
            self._modal_registered = True
        except Exception:
            _log.warning("InterruptOverlay._activate: push_modal failed", exc_info=True)

    try:
        self._render_current()
    except Exception:
        _log.exception("InterruptOverlay._activate: _render_current raised — tearing down")
        # existing teardown unchanged
        return

    _log.info(
        "InterruptOverlay._activate: exit kind=%s display=%s class_visible=%s modal_registered=%s",
        payload.kind, self.display, self.has_class("--visible"), self._modal_registered,
    )
```

### Tests (3)

- `test_apv_a_1_activate_logs_enter_and_exit` — caplog at INFO; trigger `present(approval_payload)`; assert one "enter" line and one "exit" line with `kind=APPROVAL`.
- `test_apv_a_1_focus_capture_failure_does_not_block_render` — monkeypatch `_capture_focus_caller` to raise; assert overlay still becomes `display=True` and `_render_current` ran (one approval-question child exists).
- `test_apv_a_1_push_modal_failure_logs_warning` — monkeypatch `app.push_modal` to raise; assert warning logged with `push_modal failed`; assert `_modal_registered is False` afterward.

---

## APV-A-2 — Diagnostic integration test that exercises the real failure

### Problem

There is no end-to-end test that asserts "setting `approval_state` makes a visible overlay." The closest tests stub overlay internals. Without this test, regressions slip through and the original break is invisible to CI.

### Fix

Add `tests/tui/test_approval_overlay_render.py::TestEndToEnd::test_approval_state_paints_visible_overlay`. Use the full `HermesApp` via `app.run_test()` (Textual's headless harness). Set `app.approval_state = ChoiceOverlayState(...)`. Pump events. Assert:

1. `query_one(InterruptOverlay).display is True`
2. `query_one(InterruptOverlay).has_class("--visible")` is True
3. `query_one("#approval-question", Static)` exists and `renderable` includes the question text
4. `query_one("#approval-choices", Static)` exists
5. `app.focused` is the `InterruptOverlay` (or one of its descendants)
6. The overlay's `region` has `width > 0 and height > 0` (proves layout actually allocated space — this is the assertion the bug currently fails)

```python
# tests/tui/test_approval_overlay_render.py

import asyncio
from hermes_cli.tui.state import ChoiceOverlayState
from hermes_cli.tui.overlays import InterruptOverlay

class TestEndToEnd:
    async def test_approval_state_paints_visible_overlay(self, hermes_app_factory):
        app = hermes_app_factory()
        async with app.run_test() as pilot:
            response_queue = asyncio.Queue()  # adapter expects .put
            state = ChoiceOverlayState(
                deadline=time.monotonic() + 60,
                response_queue=response_queue,
                question="Write to poem.txt",
                choices=["once", "session", "always", "deny"],
                selected=0,
                diff_text="+ hello\n",
            )
            app.approval_state = state
            await pilot.pause()  # let watcher + call_after_refresh fire
            ov = app.query_one(InterruptOverlay)
            assert ov.display is True
            assert ov.has_class("--visible")
            assert ov.region.width > 0 and ov.region.height > 0  # THIS IS THE BUG
            assert app.query_one("#approval-question", Static)
            assert app.query_one("#approval-choices", Static)
```

### Tests (3)

- `test_approval_state_paints_visible_overlay` — primary regression test, fails today.
- `test_approval_state_none_hides_overlay` — set state then None; overlay returns to `display=False`.
- `test_approval_state_focus_grabs_overlay` — verify the overlay receives focus so Enter/Esc bindings fire.

---

## APV-A-3 — Remove the `Vertical(id="overlay-layer")` wrapper

### Problem

`InterruptOverlay` is composed inside an unnecessary `Vertical(id="overlay-layer")` wrapper at `app.py:877-879`:

```python
with Vertical(id="overlay-layer"):
    from hermes_cli.tui.overlays import InterruptOverlay as _IO
    yield _IO(id="interrupt-overlay")
```

The wrapper has `#overlay-layer { height: auto; }` in `hermes.tcss:390`. Because `InterruptOverlay` declares `layer: interrupt` and `dock: top`, the parent's box still participates in the screen layout flow. When the child is `display: none`, the wrapper collapses to 0px; when the child flips to `display: block`, the wrapper must re-allocate space. This wrapper is a layout dependency that adds no value — layer-positioned widgets do not need a wrapper.

### Fix

Hoist `InterruptOverlay` to be a direct child of the screen, sibling to other layer-positioned widgets like `TTEWidget` and `HintBar`.

```python
# app.py — replace lines 877-879
from hermes_cli.tui.overlays import InterruptOverlay as _IO
yield _IO(id="interrupt-overlay")
```

Delete the `#overlay-layer { height: auto; }` block at `hermes.tcss:389-392`.

Audit existing references to `#overlay-layer`:

```bash
$ grep -rn "overlay-layer\|#overlay-layer" hermes_cli/ tests/
```

Update each to query `InterruptOverlay` directly. There is exactly one production reference (the compose site at `app.py:877-879`) and **one test reference** at `tests/tui/test_integration.py:34` (`app.query_one("#overlay-layer")`). Update `test_integration.py:34` to use `app.query_one(InterruptOverlay)` before applying this fix.

### Tests (2)

- `test_apv_a_3_no_overlay_layer_wrapper` — `app.query("#overlay-layer")` returns an empty set; `app.query_one(InterruptOverlay)` returns a single widget whose parent is the screen.
- `test_apv_a_3_interrupt_overlay_in_compose_tree` — after `compose()` runs, `InterruptOverlay` is in `app.screen.children` (or its first-level descendant).

---

## APV-A-4 — Ensure compose body has positive intrinsic height before display flip

### Problem

`InterruptOverlay.compose` (`interrupt.py:242-244`) yields only an empty `Vertical(id="interrupt-body")`:

```python
def compose(self) -> ComposeResult:
    yield Vertical(id="interrupt-body")
```

When `_activate` sets `self.display = True`, the overlay's body is empty (children get mounted *later* by `_render_approval` calls to `body.mount(...)`). Textual sizes `height: auto` against current children — an empty Vertical can compute `height: 0`. The outer `InterruptOverlay { height: auto; max-height: 30; ... }` then also computes `height: 0`, even with `--visible`. The mounting of children inside `_render_current` does not retrigger a layout reflow synchronously; the overlay may flash a 0px box and then re-layout only after `call_after_refresh(_safe_focus)` fires, by which time CSS may have settled with `display: none` due to some race.

### Fix

Render children **synchronously into `body`** before flipping `self.display = True`. Reorder `_activate`:

1. `current_kind = payload.kind`
2. `_render_current()` (mounts children into `#interrupt-body`)
3. `add_class("--visible"); self.display = True`
4. `push_modal(self)`
5. focus / countdown setup

Children are mounted on a hidden widget (Textual allows mounting onto an unmounted/hidden parent provided it is already attached to the DOM tree, which `InterruptOverlay` is, since it is composed at app start). Setting `display = True` then has a non-empty body to size against.

Alternative if mounting on a hidden widget is unsupported in Textual 8.x: set `min-height: 5` on `InterruptOverlay` so even an empty body is laid out with positive size; then children mount after display flip and grow it naturally. Pick whichever Textual 8.x semantics allow.

### Tests (3)

- `test_apv_a_4_render_completes_before_display_flip` — instrument `_render_current` and `display` setter; assert `_render_current` ran while `display is False`.
- `test_apv_a_4_overlay_height_positive_after_activate` — set state; `await pilot.pause()`; assert `ov.region.height >= 5`.
- `test_apv_a_4_min_height_fallback` — if APV-A-4's "render first" approach is rejected by Textual, this test pins `min-height: 5` in `DEFAULT_CSS`.

---

## APV-A-5 — Reactive race: avoid `display=False` rewrite after activate

### Problem

`InterruptOverlay`'s `display` reactive can race with the `--visible` CSS class. If any code path runs `self.display = False` (e.g., a stale watcher, an `on_unmount`, or `dismiss_overlay()` mid-activate), the inline-style `display: none` wins and overrides `--visible`. Search for all `self.display = False` and `display = False` assignments inside `interrupt.py` and adjacent overlay code:

```bash
$ grep -n "display\s*=\s*False" hermes_cli/tui/overlays/interrupt.py
```

`_teardown_current` (line 566) sets `display = False`. If `_teardown_current` is invoked between `_activate`'s `display = True` and the user seeing the overlay, the overlay vanishes.

### Fix

Add a one-shot guard `_activate_in_flight: bool` and refuse `_teardown_current` re-entry while `_activate_in_flight is True`:

```python
def _activate(self, payload):
    self._activate_in_flight = True
    try:
        # ... existing body ...
    finally:
        self._activate_in_flight = False

def _teardown_current(self, *, resolve, value):
    if getattr(self, "_activate_in_flight", False):
        _log.warning("InterruptOverlay._teardown_current: ignored — _activate in flight")
        return
    # ... existing body ...
```

### Tests (3)

- `test_apv_a_5_teardown_during_activate_ignored` — call `_teardown_current` from inside `_render_approval` via monkeypatch; assert teardown bailed and overlay still `display=True`.
- `test_apv_a_5_normal_teardown_works` — outside any active flow, `_teardown_current` runs normally.
- `test_apv_a_5_activate_in_flight_resets` — assert `_activate_in_flight` is False after `_activate` returns even on exception.

---

## Behavior table

| Trigger | `approval_state` value | Expected overlay state |
|---|---|---|
| Initial app start | None | `display=False`, not in modal stack |
| Tool requests approval | `ChoiceOverlayState(...)` | `display=True`, focused, modal pushed, children mounted, region > 0px |
| User selects + Enter | None (set by `_make_on_resolve`) | `display=False`, modal popped, `response_queue.put(value)` called |
| User presses Esc | None (resolved as `__cancel__`) | `display=False`, modal popped, `response_queue.put(None)` then "deny" by caller |
| Countdown expires | None (resolved as `"deny"`) | `display=False`, modal popped, `response_queue.put("deny")` called |
| State set while overlay already visible | new `ChoiceOverlayState` | `present(replace=True)` swaps in place; flash border; previous payload's `on_resolve` not invoked |

---

## Implementation order

1. **APV-A-1** first — adds the logging that proves which of -3/-4/-5 is the actual fix. Cheap, no risk.
2. **APV-A-2** second — locks in the regression test before fixing. The test must fail on `feat/textual-migration` HEAD; that failure is the evidence we are fixing the real bug.
3. **APV-A-3, APV-A-4, APV-A-5** in any order — apply one, run APV-A-2's test, see if it passes. Apply the minimum set needed to turn the test green. If APV-A-3 alone is sufficient, stop; do not apply -4 and -5. If all three are needed, that confirms the bug has multiple contributing causes.
4. Final: hand-test in real `hermes` with a write outside cwd. Confirm overlay paints, Enter confirms, Esc dismisses.

---

## Test file layout

```python
# tests/tui/test_approval_overlay_render.py

class TestApvA1Logging: ...           # 3 tests
class TestEndToEnd: ...               # 3 tests
class TestApvA3WrapperRemoval: ...    # 2 tests
class TestApvA4BodySize: ...          # 3 tests
class TestApvA5ActivateGuard: ...     # 3 tests
# Total: 14 tests
```

All tests use Textual's `async with app.run_test() as pilot` harness for the end-to-end assertions and targeted `MagicMock(spec=...)` for unit-level checks. No `@pytest.mark.skip`.

---

## Out-of-scope (deferred to APV-B / APV-C / APV-D)

- Fail-closed audit of `cli.py:12588` `return "allow"` on exception (APV-B — security)
- `stalled?` / `likely failed` hint suppression while approval-pending (APV-C)
- Body rendering proposed write content as if committed (APV-C)
- Bare reasoning text + "rendered as text" mid-stream divider (APV-D)
