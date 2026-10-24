# Composer — Single Hint Row Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** M-CMP-1 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_composer_single_hint.py`
**Estimated tests:** ~8

---

## Summary

During the approval-overlay-during-stream state, two hint variants appear simultaneously in the composer area: `^C interrupt · Esc dismiss` (the streaming placeholder) and `Type a message · @file · /cmd · $skill · !shell` (the idle placeholder). The placeholder text is managed by `_refresh_placeholder()` in `hermes_cli/tui/input/widget.py` (line 370) — it IS the single write site for `self.placeholder`. The bug: when the approval overlay (`InterruptOverlay` with `--visible` class) is open, `_refresh_placeholder` does not emit an overlay-appropriate hint. Instead it falls through to the idle placeholder (if `self.disabled` is transiently False during a focus refresh) or leaves a stale value.

Note: There is no `composer/` subdirectory. The composer/input widget is `hermes_cli/tui/input/widget.py` (`HermesInput`). There are no `streaming_hint.py` or `idle_hint.py` modules. The compose tree has a single input widget with no duplicate hint labels (verified: only `Static("❯ ", id="input-chevron")` and a spinner overlay, neither is a hint label).

---

## M-CMP-1 — Overlay-open placeholder not explicitly set

### Problem

`_refresh_placeholder()` (line 370) priority order:

```python
if self.disabled:
    self.placeholder = "running…  ·  Ctrl+C to interrupt"
    return
if self.assist == AssistKind.PICKER:
    ...
if self._rev_mode:
    ...
if self.has_class("--bash-mode"):
    ...
if self.assist == AssistKind.OVERLAY:
    return   # ← PASSIVE early exit: leaves placeholder UNCHANGED
if self.error_state:
    ...
# else: idle placeholder
self.placeholder = self._idle_placeholder
```

Two problems:
1. `self.assist == AssistKind.OVERLAY` handles the slash-command completion overlay, NOT the `InterruptOverlay` (approval interrupt). The approval interrupt does not set `AssistKind.OVERLAY`.
2. Even for the slash-command overlay, the current guard is passive (returns without setting) — the placeholder is whatever was set on the previous call.

When the approval overlay opens while streaming:
- `self.disabled` may briefly become False during focus transitions.
- `_refresh_placeholder()` fires (triggered by focus or state change).
- The `AssistKind.OVERLAY` guard does not fire (wrong overlay type).
- Falls through to idle placeholder → writes "Type a message..." over the streaming hint.

The interrupt overlay's visibility can be detected via the `--visible` CSS class on `InterruptOverlay` (id `"interrupt-overlay"` in the DOM).

### Fix

**Part A — add overlay detection helper:**

```python
# input/widget.py
def _interrupt_overlay_visible(self) -> bool:
    try:
        overlay = self.app.query_one("#interrupt-overlay")
        return overlay.has_class("--visible")
    except Exception:  # il-ex-1-exempt: pre-mount DOM query; expected to fail before mount
        return False
```

**Part B — insert as highest-priority guard in `_refresh_placeholder`:**

```python
# input/widget.py — _refresh_placeholder, FIRST branch:
if self._interrupt_overlay_visible():
    self.placeholder = "Tab · Enter confirm · Esc dismiss"
    return
if self.disabled:
    self.placeholder = "running…  ·  Ctrl+C to interrupt"
    return
# existing logic continues...
```

**Part C — make `AssistKind.OVERLAY` branch explicit (not passive):**

```python
# Replace the passive `return` for AssistKind.OVERLAY:
if self.assist == AssistKind.OVERLAY:
    self.placeholder = "/cmd · $skill · Enter send · Esc cancel"
    return
```

### Behavior table

| `_interrupt_overlay_visible()` | `self.disabled` | `assist` | Placeholder |
|---|---|---|---|
| True | any | any | `"Tab · Enter confirm · Esc dismiss"` |
| False | True | any | `"running…  ·  Ctrl+C to interrupt"` |
| False | False | OVERLAY | `"/cmd · $skill · Enter send · Esc cancel"` |
| False | False | other | `self._idle_placeholder` |

### Tests (8)

- `test_interrupt_overlay_visible_sets_overlay_hint` — mount with `--visible` on `#interrupt-overlay`; call `_refresh_placeholder`; assert overlay placeholder set.
- `test_interrupt_overlay_beats_streaming` — overlay visible AND `self.disabled=True`; assert overlay hint wins.
- `test_streaming_hint_without_overlay` — `disabled=True`, overlay not visible; assert streaming hint.
- `test_idle_hint_default` — neither disabled nor overlay; assert idle placeholder.
- `test_assist_overlay_shows_explicit_hint` — `assist == AssistKind.OVERLAY`, no interrupt overlay; assert command overlay placeholder (not unchanged from prior state).
- `test_overlay_close_restores_streaming_hint` — overlay closes while streaming; call `_refresh_placeholder`; assert streaming hint.
- `test_overlay_visible_before_mount_does_not_raise` — pre-mount state; assert no exception.
- `test_screenshot_repro_single_hint` — simulate stream + interrupt overlay open; assert exactly one placeholder string, not two different hints visible simultaneously.

---

## Implementation order

1. Add `_interrupt_overlay_visible()` helper with exception guard.
2. Insert overlay guard as first branch in `_refresh_placeholder`.
3. Make `AssistKind.OVERLAY` branch explicit.
4. Write tests in declared order.

---

## Test file layout

```python
# tests/tui/test_composer_single_hint.py

class TestPlaceholderPriority: ...        # 4 tests
class TestOverlayDetection: ...           # 2 tests
class TestRegression: ...                 # 2 tests
# Total: 8 tests
```
