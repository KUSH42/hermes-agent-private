# Resize — OutputPanel & RichLog Hardening

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** RZ-OP-H2, RZ-OP-H3, RZ-OP-L3, RZ-OP-L4, RZ-OP-L7
**Test file:** `tests/tui/test_resize_output_panel.py`
**Estimated tests:** 19

---

## Summary

`OutputPanel.on_resize` runs the two-pass `_resolve_layout`
(`docs/concept.md` 375–381) on **every** raw cascade event — height-only
resizes, sub-threshold width nudges, repeated identical events. The handler
contains a bare-swallow violation (`except Exception: pass`) and `on_mount`
contains an identical violation for the same width-capture path; a third
bare-swallow exists in `_clear_thinking_reserve`. Adjacent
`CopyableRichLog.on_resize` trusts an unchecked invariant. This spec gates
heavy work on observable change, replaces all three swallows with logged
paths, and guards the width invariant.

---

## RZ-OP-H2 — Gate `_resolve_layout` on layout-relevant change

### Problem

`widgets/output_panel.py:522-524`:

```python
def on_resize(self, event: Any) -> None:
    self._resolve_layout()
    ...
```

`_resolve_layout` is the two-pass pressure-band fixed-point per
`docs/concept.md` lines 375–381 — it walks every mounted ToolPanel,
recomputes pressure twice, and writes density tiers. It runs on every
Textual cascade event regardless of whether width or pressure-band changed.
Height-only drag and identical re-cascades all pay full cost.

### Fix

Add `self._last_resize_geom: tuple[int, int] = (-1, -1)` in
`OutputPanel.__init__` (alongside `self._anchored_pending_count`). Then gate
`_resolve_layout` in `on_resize`:

```python
# In __init__:
self._last_resize_geom: tuple[int, int] = (-1, -1)

# In on_resize:
def on_resize(self, event: Any) -> None:
    new_w = getattr(getattr(event, "size", None), "width", 0)
    new_h = getattr(getattr(event, "size", None), "height", 0)
    last_w, last_h = self._last_resize_geom
    if new_w != last_w or new_h != last_h:
        self._resolve_layout()
        self._last_resize_geom = (new_w, new_h)
    # ... existing OUTPUT_PANEL_WIDTH_READY and scroll-anchor logic
```

The scroll-anchor logic (lines 539–550) **must still run on every event**:
Textual fires Resize after virtual_size changes too, and the anchor is what
keeps the pin at the bottom during streaming. Only the layout pass is gated.

### Behaviour table

| Old (w, h) | New (w, h) | `_resolve_layout` runs? | Scroll anchor runs? |
|-----------|-----------|------------------------|---------------------|
| (-1, -1)  | (100, 30) | yes (first event)      | yes |
| (100, 30) | (100, 30) | no                     | yes |
| (100, 30) | (100, 25) | yes (h changed)        | yes |
| (100, 30) | (80, 30)  | yes (w changed)        | yes |
| (100, 30) | (0, 0)    | yes (geom changed)     | yes |

### Tests (6)

- `test_first_resize_runs_resolve_layout` — fresh panel, fire Resize(100,30),
  assert `_resolve_layout` invoked once.
- `test_identical_resize_skips_resolve_layout` — fire (100,30) twice, assert
  `_resolve_layout` invoked once total.
- `test_height_change_runs_resolve_layout` — fire (100,30) then (100,25),
  assert invoked twice.
- `test_width_change_runs_resolve_layout` — fire (100,30) then (80,30),
  assert invoked twice.
- `test_scroll_anchor_runs_every_resize` — fire (100,30) twice, assert
  `scroll_end` queued each time (when `_user_scrolled_up=False` and
  `MessagePanel` mounted).
- `test_geom_cache_updated_after_run` — fire (100,30), assert
  `_last_resize_geom == (100, 30)`.

---

## RZ-OP-H3 — Replace bare swallows on width capture (on_resize and on_mount)

### Problem

There are **two** bare `except Exception: pass` violations covering the same
width-capture path:

**Site A — `widgets/output_panel.py:526-533` (`on_resize`)**:

```python
if not OUTPUT_PANEL_WIDTH_READY.is_set():
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
            OUTPUT_PANEL_WIDTH_READY.set()
    except Exception:
        pass
```

**Site B — `widgets/output_panel.py:214-223` (`on_mount`)**:

```python
try:
    w = self.size.width
    if w > 0:
        self.app._startup_output_panel_width = max(1, w - 1)
        OUTPUT_PANEL_WIDTH_READY.set()
except Exception:
    # best-effort UI update; widget may not be mounted
    pass
```

Both violate the project exception rule. Both leave `OUTPUT_PANEL_WIDTH_READY`
unset if `self.size.width` raises (panel detached or Textual internal error),
potentially causing producer deadlock.

### Fix

Apply the same pattern to both sites: split the `try` to isolate the width
read, log the failure, then apply the `w > 0` gate as before.

**Site A (`on_resize`):**
```python
if not OUTPUT_PANEL_WIDTH_READY.is_set():
    try:
        w = self.size.width
    except Exception:
        _log.warning("OutputPanel.on_resize: size.width unavailable", exc_info=True)
        w = 0
    if w > 0:
        self.app._startup_output_panel_width = max(1, w - 1)
        OUTPUT_PANEL_WIDTH_READY.set()
```

**Site B (`on_mount`):**
```python
try:
    w = self.size.width
except Exception:
    _log.warning("OutputPanel.on_mount: size.width unavailable", exc_info=True)
    w = 0
if w > 0:
    self.app._startup_output_panel_width = max(1, w - 1)
    OUTPUT_PANEL_WIDTH_READY.set()
# else: on_resize will set it once Textual completes initial layout
```

The width capture stays best-effort (w > 0 gate), but failures are now
logged. Producer deadlock is addressed in RZ-OP-L3.

### Tests (4)

- `test_on_resize_width_capture_logs_on_failure` — patch `size` property on
  `OutputPanel` to raise, fire on_resize, assert WARNING log with `exc_info`.
- `test_on_resize_width_capture_does_not_set_event_on_zero` — patch
  `size.width = 0`, fire on_resize, assert `OUTPUT_PANEL_WIDTH_READY.is_set()`
  False.
- `test_on_resize_width_capture_sets_event_on_positive` — patch
  `size.width = 100`, fire on_resize, assert event is set and
  `app._startup_output_panel_width == 99`.
- `test_on_mount_width_capture_logs_on_failure` — patch `size` property to
  raise in an `__init__`-constructed panel, call `on_mount()` directly, assert
  WARNING log with `exc_info`.

---

## RZ-OP-L3 — Producer deadlock fallback for WIDTH_READY

### Problem

`OUTPUT_PANEL_WIDTH_READY` is the gate that prelaunch banner producer waits
on (see SPEC-STARTUP-OPT-2-PRELAUNCH-WORKER). If every Resize event delivers
`size.width == 0` (rare but observed in some tmux configs during very early
mount), the gate is never set; producer joins indefinitely.

### Fix

Add a deadline timer in `OutputPanel.on_mount` (~2 s) that force-sets
`OUTPUT_PANEL_WIDTH_READY` if still unset, with a sensible default
(`app._startup_output_panel_width = 79` — 80-col terminal minus 1 for the
vertical scrollbar, matching the `max(1, w - 1)` pattern in the normal path).
Log a single WARNING when the fallback fires so the operator can correlate
with their terminal env.

**Important**: the `set_timer` call must be placed *after* the `try/except`
width-capture block in `on_mount` (after the fix in RZ-OP-H3 Site B is applied)
so that the timer registration is not inside the swallow boundary.

```python
# Appended to on_mount after the width-capture block (H3 Site B fix):
self.set_timer(2.0, self._force_width_ready_fallback)

def _force_width_ready_fallback(self) -> None:
    if OUTPUT_PANEL_WIDTH_READY.is_set():
        return
    _log.warning(
        "OutputPanel: WIDTH_READY fallback fired "
        "(no resize delivered width>0 within 2s)"
    )
    if not getattr(self.app, "_startup_output_panel_width", None):
        self.app._startup_output_panel_width = 79  # 80-col default minus scrollbar
    OUTPUT_PANEL_WIDTH_READY.set()
```

The `cli.py` producer already has `OUTPUT_PANEL_WIDTH_READY.wait(timeout=2.0)`
(cli.py:5022) as its own timeout, so the 2s timer provides belt-and-suspenders:
the fallback fires slightly after the producer gives up on a zero-width scenario,
but it also handles the case where a second producer call is made after the first
wait expires.

### Tests (3)

- `test_fallback_fires_when_resize_never_set` — mount panel, never fire
  resize, advance virtual time 2.1 s, assert `OUTPUT_PANEL_WIDTH_READY.is_set()`
  True + WARNING log present.
- `test_fallback_does_not_fire_when_resize_set_normally` — mount, fire
  resize w=100, advance 2.1 s, assert no WARNING log and
  `app._startup_output_panel_width == 99`.
- `test_fallback_does_not_overwrite_existing_positive_width` — set
  `app._startup_output_panel_width = 50` (non-zero/non-None) before timer
  fires, advance 2.1 s, assert width remains 50 (the `not getattr(...)` guard
  protects any truthy value, including 50).

---

## RZ-OP-L4 — Log `_clear_thinking_reserve` swallow

### Problem

`widgets/output_panel.py:553-559`:

```python
def _clear_thinking_reserve(tw) -> None:
    try:
        tw.clear_reserve()
    except Exception:
        # best-effort UI update; widget may not be mounted
        pass
```

Comment present but no log. Project rule: comment **plus** log, or comment
that explains why log is genuinely wrong (e.g. fires every frame, log spam).
Here it fires per turn-completion, so a `_log.debug` is cheap.

### Fix

```python
def _clear_thinking_reserve(tw) -> None:
    try:
        tw.clear_reserve()
    except Exception:
        # best-effort UI update; widget may have been unmounted between
        # the turn-completion signal and this call
        _log.debug("clear_thinking_reserve: tw.clear_reserve() failed", exc_info=True)
```

### Tests (2)

- `test_clear_reserve_logs_on_failure` — pass mock `tw` whose `clear_reserve`
  raises, assert DEBUG log emitted.
- `test_clear_reserve_silent_on_success` — pass mock that succeeds, assert
  `tw.clear_reserve()` was called exactly once and no DEBUG log was emitted.

---

## RZ-OP-L7 — Guard `CopyableRichLog._render_width` on zero

### Problem

`widgets/renderers.py:116-118`:

```python
def on_resize(self, event: events.Resize) -> None:
    self._render_width = event.size.width
```

Comment claims invariant `event.size.width > 0` but no guard. If invariant
breaks, `_render_width = 0`, `write()` then sees width=0 and falls back to
`scrollable_content_region.width` — which is also 0 pre-layout. Result:
text collapses to ~1-14 chars (the bug `_render_width` was added to fix).

### Fix

Guard the assignment; only update when width > 0.

```python
def on_resize(self, event: events.Resize) -> None:
    w = event.size.width
    if w > 0:
        self._render_width = w
    else:
        _log.debug("CopyableRichLog.on_resize: event.size.width == 0; skipping update")
```

### Tests (4)

- `test_render_width_updated_on_positive` — fire Resize(80, 24), assert
  `_render_width == 80`.
- `test_render_width_preserved_on_zero` — set `_render_width = 80`, fire
  Resize(0, 24), assert `_render_width` still 80 and DEBUG logged.
- `test_render_width_initial_state` — fresh widget, `_render_width is None`.
- `test_render_width_handles_zero_then_positive` — fire (0,24), then
  (100,24), assert final `_render_width == 100`.

---

## Implementation order

1. **RZ-OP-H3** (both Site A in `on_resize` and Site B in `on_mount`) +
   **RZ-OP-L4** + **RZ-OP-L7** — independent logging/guard fixes; lowest risk.
2. **RZ-OP-L3** — fallback timer; must come after H3 Site B so the
   `set_timer` call is not inside the swallow boundary.
3. **RZ-OP-H2** — perf gate; touches the same handler as H3 Site A but
   independent logic; land H3 first to avoid merge churn on the swallow
   refactor.

---

## Test file layout

```python
# tests/tui/test_resize_output_panel.py

class TestResolveLayoutGate: ...        # 6 tests (H2)
class TestWidthCaptureSwallow: ...      # 4 tests (H3: 3 on_resize + 1 on_mount)
class TestWidthReadyFallback: ...       # 3 tests (L3)
class TestClearThinkingReserveLog: ...  # 2 tests (L4)
class TestRichLogWidthGuard: ...        # 4 tests (L7)
# Total: 19 tests
```

Mounted-DOM tests use `App.run_test` with a fake Pilot; pure-logic tests
construct `OutputPanel` via `__new__` with manual reactive injection.
