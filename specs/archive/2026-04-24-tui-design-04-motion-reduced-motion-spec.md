# TUI Design 04 — Motion And Reduced Motion Spec

**Status:** DRAFT
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** MOTION-1, MOTION-2, MOTION-3, MOTION-4
**Test file:** `tests/tui/test_motion_reduced_motion.py`
**Estimated tests:** 7

---

## Summary

Make reduced-motion behavior real across the thinking widget and drawbraille overlay, and fix nameplate error-state regressions caused by animation lifecycle assumptions.

---

## MOTION-1 — ThinkingWidget still animates in reduced-motion mode

### Problem

`hermes_cli/tui/widgets/thinking.py:L338-L366` resolves reduced motion to LINE mode:

```python
if self.app.has_class("reduced-motion"):
    return ThinkingMode.LINE
```

`hermes_cli/tui/widgets/thinking.py:L431-L463` still creates an animated label and starts a timer:

```python
self._label_line = _LabelLine("flash", id="thinking-label", _lock=threading.Lock())
self._timer = self.set_interval(1.0 / hz, self._tick)
```

`hermes_cli/tui/widgets/thinking.py:L560-L596` then ticks the effect continuously. Reduced motion only shrinks the widget; it does not stop motion.

### Fix

Add a reduced-motion branch in `activate()` before resolving animated engine/effect:

```python
if self.app.has_class("reduced-motion"):
    self.add_class("--active", "--mode-line")
    self.app.add_class("thinking-active")
    self._substate = "WORKING"
    self._activate_time = time.monotonic()
    if self._label_line is None:
        self._label_line = _LabelLine("breathe", id="thinking-label", _lock=threading.Lock())
        _schedule_awaitable(self.mount(self._label_line))
    self.call_after_refresh(lambda: self._label_line.update_static("Thinking...") if self._label_line else None)
    return
```

Do not start `_timer` in this branch.

### Tests (2)

- `test_thinking_widget_reduced_motion_has_no_timer` — add `reduced-motion`, activate, and assert `_timer is None`.
- `test_thinking_widget_reduced_motion_renders_static_label` — activate reduced-motion and assert label text is static after refresh.

---

## MOTION-2 — Drawbraille overlay ignores reduced-motion

### Problem

`hermes_cli/tui/app.py:L774-L780` adds `reduced-motion` from env/config, but `hermes_cli/tui/drawbraille_overlay.py:L683-L737` starts animation whenever config enables the overlay:

```python
if not cfg.enabled:
    return
...
self.add_class("-visible")
self._start_anim()
```

The most intense animation path still runs when users explicitly request reduced motion.

### Fix

Add an early reduced-motion guard in `DrawbrailleOverlay.show()`:

```python
if self.app.has_class("reduced-motion"):
    if self.has_class("-visible"):
        self._do_hide()
    return
```

Place it after `_ensure_orchestrator()` / `_ensure_renderer()` and before syncing animation reactives. This avoids leaving stale visible state.

### Tests (2)

- `test_drawbraille_overlay_does_not_start_under_reduced_motion` — with `reduced-motion`, call `show(enabled=True)` and assert `-visible` is absent and `_anim_handle is None`.
- `test_drawbraille_overlay_hides_existing_overlay_when_reduced_motion_enabled` — start visible, add reduced-motion, call `show()`, and assert it hides.

---

## MOTION-3 — Nameplate error state is broken by missing pulse method

### Problem

`hermes_cli/tui/widgets/__init__.py:L685-L695` defines `AssistantNameplate(Widget)`, not `PulseMixin`.

`hermes_cli/tui/widgets/__init__.py:L1068-L1076` calls `_pulse_stop()` before applying error class:

```python
self._pulse_stop()
self.remove_class("--active", "--idle")
self.add_class("--error")
```

The missing method raises `AttributeError`, the broad `except` swallows it, and `--error` is never added.

### Fix

Apply the error visual state before optional animation cleanup, and guard the pulse call:

```python
self.remove_class("--active", "--idle")
self.add_class("--error")
if hasattr(self, "_pulse_stop"):
    self._pulse_stop()
self.refresh()
```

Do not introduce `PulseMixin`; the nameplate already owns its timer.

### Tests (1)

- `test_nameplate_error_hook_adds_error_class_without_pulsemixin` — call `_on_error_set()` on `AssistantNameplate` and assert `--error` is present.

---

## MOTION-4 — Effects-disabled nameplate never registers error hooks

### Problem

`hermes_cli/tui/widgets/__init__.py:L740-L784` returns early when effects are disabled:

```python
if not self._effects_enabled:
    return
...
self.app.hooks.register("on_error_set", self._on_error_set, ...)
```

Static nameplates never receive error-set/error-clear hooks, so error state disappears from that chrome.

### Fix

Move hook registration above the effects-enabled early return:

```python
try:
    self.app.hooks.register("on_error_set", self._on_error_set, owner=self, priority=100, name="nameplate_error_set")
    self.app.hooks.register("on_error_clear", self._on_error_clear, owner=self, priority=100, name="nameplate_error_clear")
except Exception:
    pass

if not self._effects_enabled:
    return
```

Keep decrypt/morph timer setup behind the effects guard.

### Tests (2)

- `test_nameplate_registers_error_hooks_when_effects_disabled` — mount with `effects_enabled=False`, fire error hook, and assert `--error`.
- `test_nameplate_effects_disabled_does_not_start_animation_timer` — mount with `effects_enabled=False` and assert `_timer is None`.

---

## Implementation order

1. MOTION-3 first — fixes a real error-state bug independent of reduced-motion policy.
2. MOTION-4 second — ensures the same error path works for static nameplates.
3. MOTION-1 third — changes thinking timer lifecycle and needs focused verification.
4. MOTION-2 fourth — drawbraille suppression depends only on the app reduced-motion class.

---

## Test file layout

```python
# tests/tui/test_motion_reduced_motion.py

class TestNameplateErrorState: ...      # 3 tests
class TestThinkingReducedMotion: ...    # 2 tests
class TestDrawbrailleReducedMotion: ... # 2 tests
# Total: 7 tests
```

Use mounted widget tests for timer/focus behavior. Do not run `python -m pytest tests/tui/` as a full suite.
