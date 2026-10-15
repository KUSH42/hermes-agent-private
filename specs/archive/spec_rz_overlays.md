# Resize — Overlay Gating

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** RZ-OV-M4, RZ-OV-M5, RZ-OV-M7
**Test file:** `tests/tui/test_resize_overlays.py`
**Estimated tests:** 11

---

## Summary

Three overlays run resize work that should be threshold-gated:
`HistorySearchOverlay` re-renders all results on every cascade,
`KeymapOverlay` re-runs DOM update on every cascade despite caring only
about the 80-col boundary, and `CompletionOverlay` writes
`styles.max_height` on every cascade despite caring only about height
changes. This spec narrows each handler to the dimension(s) and
threshold(s) that actually drive its content.

---

## RZ-OV-M4 — HistorySearchOverlay: width-delta gate

### Problem

`widgets/overlays.py:838-845`:

```python
def on_resize(self) -> None:
    """Re-render results to update truncation width after terminal resize."""
    if self.has_class("--visible"):
        try:
            query = self.query_one("#history-search-input", Input).value
        except NoMatches:
            query = ""
        self._render_results(query)
```

`_render_results` re-runs the entire FTS5 query result formatter on every
resize cascade. Truncation width changes only with column count; height
changes do not affect output. While dragging vertically, the overlay
re-renders unnecessarily — and the FTS5 result list can be large.

### Fix

Track last column width; gate `_render_results` on width change.

Add `_last_render_w` to the existing `__init__` at `overlays.py:472`
(after `self._query_history: list[str] = []`):

```python
self._last_render_w: int = 0
```

Replace the `on_resize` method at `overlays.py:838-845`:

```python
def on_resize(self) -> None:
    if not self.has_class("--visible"):
        return
    try:
        new_w = self.app.size.width
    except Exception:
        _log.debug("HistorySearchOverlay.on_resize: app size unavailable", exc_info=True)
        return
    if new_w == self._last_render_w:
        return
    self._last_render_w = new_w
    try:
        query = self.query_one("#history-search-input", Input).value
    except NoMatches:
        query = ""
    self._render_results(query)
```

### Tests (4)

- `test_first_resize_when_visible_renders` — `--visible` class set, fresh
  overlay, fire on_resize, assert `_render_results` called once.
- `test_identical_resize_skips_render` — fire twice with same width, assert
  called once.
- `test_width_change_renders` — set `_last_render_w=80`, app width 100, fire
  on_resize, assert `_render_results` called.
- `test_resize_when_hidden_skips_render` — overlay lacks `--visible`, fire
  on_resize, assert `_render_results` not called.

---

## RZ-OV-M5 — KeymapOverlay: gate on 80-col threshold

### Problem

`widgets/overlays.py:374-375`:

```python
def on_resize(self) -> None:
    self._update_content()
```

`_update_content` queries `self.app.size.width` and switches between
`_CONTENT_WIDE` and `_CONTENT_NARROW` based on the **single** boundary
`w >= 80`. Yet it fires `query_one` + `Static.update` on every cascade
event, even when no boundary crossed.

### Fix

Use `crosses_threshold` from `resize_utils`. `KeymapOverlay` currently has
no `__init__`; add one to initialize `_last_resize_w`. Initial narrow/wide
state is already applied by `on_mount` (existing `self._update_content()`
call at line 368), so `on_resize` is only responsible for subsequent
threshold crossings — no special first-event logic needed.

Dead-band for threshold 80: `HYSTERESIS=2` → `lo=78, hi=82`. Values in
`[78, 82)` do not fire; values outside both sides crossing the band do.

Note: `crosses_threshold(0, w, 80)` fires only when `w >= 82` (moving from
below to above) because `old=0 < lo=78`. It does NOT fire when `w=70`
(both old and new are below `lo`). This is correct — `on_mount` covers the
initial state.

```python
from hermes_cli.tui.resize_utils import crosses_threshold

def __init__(self, **kwargs: Any) -> None:
    super().__init__(**kwargs)
    self._last_resize_w: int = 0

def on_resize(self) -> None:
    try:
        w = self.app.size.width
    except Exception:
        _log.debug("KeymapOverlay.on_resize: app size unavailable", exc_info=True)
        return
    if crosses_threshold(self._last_resize_w, w, 80):
        self._update_content()
    self._last_resize_w = w
```

### Tests (4)

- `test_first_resize_above_80_fires_update` — `_last_resize_w=0`, fire
  with w=100 (`crosses_threshold(0, 100, 80)`: `was_below=True`,
  `now_above=True` → fires), assert `_update_content` called.
- `test_first_resize_below_80_skips_update` — `_last_resize_w=0`, fire
  with w=70 (`crosses_threshold(0, 70, 80)`: `was_below=True`,
  `now_above=False` → no fire), assert `_update_content` not called
  (initial state already set by `on_mount`).
- `test_no_crossing_skips_update` — `_last_resize_w=100`, fire w=110,
  assert `_update_content` not called.
- `test_crossing_threshold_updates` — `_last_resize_w=100`, fire w=70
  (`crosses_threshold(100, 70, 80)`: `was_above=(100>=82)=True`,
  `now_below=(70<78)=True` → fires), assert `_update_content` called.

---

## RZ-OV-M7 — CompletionOverlay: gate max-height on height change

### Problem

`completion_overlay.py:172-177`:

```python
# B1: cap max-height dynamically so overlay does not clip at short terminal heights
avail = max(4, event.size.height - 8)
try:
    self.styles.max_height = avail
except Exception:
    logger.debug("CompletionOverlay.on_resize: max_height set failed", exc_info=True)
```

`styles.max_height = ...` triggers a Textual style write + compositor
invalidation. The computed `avail` only changes when terminal height
changes; width-only resize wastes the write.

### Fix

Cache last applied `avail`; skip when unchanged.

`CompletionOverlay` has no `__init__`; its instance fields are initialized
in `on_mount` alongside the existing `_last_applied_w = 0` field (line
156). Add `_last_applied_max_h = -1` there. The `-1` sentinel ensures the
first resize event always applies the height cap regardless of terminal
size.

Add to `on_mount` (alongside existing `_last_applied_w` initialization):

```python
self._last_applied_max_h: int = -1
```

Replace the `on_resize` max-height block:

```python
avail = max(4, event.size.height - 8)
if avail != self._last_applied_max_h:
    try:
        self.styles.max_height = avail
        self._last_applied_max_h = avail
    except Exception:
        logger.debug("CompletionOverlay.on_resize: max_height set failed", exc_info=True)
```

### Tests (3)

- `test_first_resize_sets_max_height` — fresh overlay, fire (80,30), assert
  `styles.max_height = 22` and cache updated.
- `test_height_unchanged_skips_set` — cache=22, fire (80,30) again, assert
  `styles.max_height` setter not invoked second time (use mock).
- `test_height_change_applies` — cache=22, fire (80,40), assert setter
  called with 32.

---

## Implementation order

Independent. Suggested order: M5 (smallest), M7 (style write reduction),
M4 (largest behaviour change).

---

## Test file layout

```python
# tests/tui/test_resize_overlays.py

class TestHistorySearchOverlayGate: ...    # 4 tests (M4)
class TestKeymapOverlayThreshold: ...      # 4 tests (M5)
class TestCompletionOverlayMaxHeight: ...  # 3 tests (M7)
# Total: 11 tests
```

`HistorySearchOverlay` and `KeymapOverlay` instantiated via `__new__` with
manual `app` injection (a `SimpleNamespace(size=Size(w, h))`).
`CompletionOverlay` uses the `_FakeApp` pattern from existing
`test_completion_overlay.py`.
