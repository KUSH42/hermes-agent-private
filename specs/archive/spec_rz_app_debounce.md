# Resize — App Debounce & Flush Hygiene

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** RZ-APP-H1, RZ-APP-H4, RZ-APP-L1, RZ-APP-L6
**Test file:** `tests/tui/test_resize_app_flush.py`
**Estimated tests:** 14

---

## Summary

`HermesApp.on_resize` debounces 60 ms and runs `_flush_resize`, which mutates
emoji registry, min-size overlay, auto-compact, and pane mode. Three problems:
the 60 ms constant is unjustified, an `AttributeError` on `event.size`
silently aborts the flush, and the flush re-runs all four steps even when
width is unchanged (height-only drag triggers full path). This spec documents
the debounce window, replaces the silent return with a WARNING-level log, and gates
each step on the dimension that actually feeds it.

---

## RZ-APP-H1 — Document debounce scope

### Problem

`app.py:1013` `_RESIZE_DEBOUNCE_S = 0.06` carries no comment. Readers cannot
tell whether the value is tuned, why it is 60 ms not 100, and — critically —
that the debounce **only protects app-level work** (`_maybe_reload_emoji`,
`_recompute_auto_compact`, `_apply_min_size_overlay`, `_pane_manager.on_resize`).
Textual cascades raw `Resize` events to every child widget regardless. The
debounce does **not** rate-limit OutputPanel layout, ToolGroup narrow-class
flips, or any other child handler.

### Fix

Inline comment on the constant explaining (a) what the window protects, (b)
what it does **not** protect, (c) tuning rationale (60 ms ≈ one frame at 16
Hz drag — coalesces a typical drag burst without adding visible latency).

```python
# Resize debounce window — coalesces app-level work only:
#   _maybe_reload_emoji, _recompute_auto_compact,
#   _apply_min_size_overlay, _pane_manager.on_resize.
# Child widgets receive raw Resize cascades from Textual; child-level
# rate-limiting is each widget's responsibility (use crosses_threshold
# from resize_utils for dead-band gating).
# 60 ms ≈ one frame at typical drag burst rate; small enough that the
# user does not perceive latency, large enough to coalesce the burst.
_RESIZE_DEBOUNCE_S: float = 0.06
```

### Tests (2)

- `test_debounce_constant_documented` — inspect source via `inspect.getsource`,
  assert comment block above constant references "child widgets" and "60 ms".
- `test_debounce_does_not_apply_to_children` — inspect
  `HermesApp.on_resize` source via `inspect.getsource`; assert it does NOT
  call `OutputPanel.on_resize` or any child `on_resize` directly (i.e. the
  debounce only defers the four app-level steps, not the Textual cascade).
  This is a static / source-inspection test — no Pilot required.

---

## RZ-APP-H4 — Replace silent AttributeError swallow

### Problem

`app.py:1046-1051`:

```python
try:
    size = event.size
    w = size.width
    h = size.height
except AttributeError:
    return
```

If `event` ever lacks `size` (test stubs, future Textual change), the entire
flush — emoji reload, min-size overlay, auto-compact, pane mode — silently
aborts. No log, no telemetry. Project rule: every `except` must re-raise, log
with `exc_info=True`, or carry an explicit comment. None apply.

### Fix

Replace bare swallow with `logger.warning(..., exc_info=True)` (the module-level
logger in `app.py` is `logger`, not `_log`). The flush still returns (continuing
would cause NPEs on `w`/`h`), but the failure is now visible in logs.

```python
try:
    size = event.size
    w = size.width
    h = size.height
except AttributeError:
    logger.warning(
        "_flush_resize: pending event lacked .size; skipping flush", exc_info=True
    )
    return
```

### Tests (3)

- `test_flush_logs_on_missing_size` — pass a `SimpleNamespace()` (no `.size`)
  as `_pending_resize`, run `_flush_resize`, assert `caplog` captures
  `WARNING` with `_flush_resize` in message.
- `test_flush_returns_after_missing_size` — same setup, assert that
  `_apply_min_size_overlay` was NOT called (i.e. execution halted at the
  except branch). Note: `_pending_resize` is cleared before the try/except in
  both the current code and the new code, so testing it here would be
  vacuously true; test the guarded steps instead.
- `test_flush_normal_path_no_warning` — pass a stub event constructed as
  `SimpleNamespace(size=SimpleNamespace(width=100, height=30))` as
  `_pending_resize`, run `_flush_resize`, assert `caplog` contains no
  WARNING-level entries.

---

## RZ-APP-L1 — see RZ-APP-H1 (rolled in)

Folded into H1. No separate fix.

---

## RZ-APP-L6 — Width-change gate on flush steps

### Problem

`_flush_resize` runs all four steps on **every** debounced flush, including
height-only resizes (e.g. user drags terminal vertical edge). Pane mode and
auto-compact depend solely on width; min-size overlay depends on width and
height; emoji reload depends on cell pixel size (orthogonal to terminal
dimensions). Re-running auto-compact and pane-mode on height-only resizes is
wasted work.

### Fix

Track last-flushed `(w, h)` on `HermesApp`. Add to `__init__` near the
existing `_pending_resize` declaration (around `app.py:600`):

```python
self._last_flushed_size: tuple[int, int] = (-1, -1)
```

Compare on flush; gate each step on the dimension(s) it cares about:

| Step | Depends on | Re-run when |
|------|-----------|-------------|
| `_maybe_reload_emoji` | cell px | always (cell px is independent) |
| `_apply_min_size_overlay` | (w, h) | w or h changed |
| `_recompute_auto_compact` | w | w changed |
| `_pane_manager.on_resize` | (w, h) | w or h changed |
| Hard floor `compact = True` | w | w changed |

```python
def _flush_resize(self) -> None:
    event = self._pending_resize
    if event is None:
        return
    self._pending_resize = None
    self._resize_timer = None
    try:
        size = event.size
        w, h = size.width, size.height
    except AttributeError:
        logger.warning("_flush_resize: pending event lacked .size", exc_info=True)
        return

    last_w, last_h = self._last_flushed_size  # init (-1, -1) in __init__
    width_changed = w != last_w
    geom_changed  = width_changed or h != last_h

    self._maybe_reload_emoji(event)  # cell-px gated internally
    if geom_changed:
        self._apply_min_size_overlay(w, h)
    if width_changed:
        self._recompute_auto_compact()
        if w < 30 and not self.compact:
            self.compact = True
    if geom_changed and getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
        if self._pane_manager.on_resize(w, h):
            self._pane_manager._apply_layout(self)

    self._last_flushed_size = (w, h)
```

### Tests (9)

- `test_first_flush_runs_all_steps` — `_last_flushed_size = (-1, -1)`, flush
  with (100, 30); assert all 5 steps invoked.
- `test_height_only_resize_skips_auto_compact` — flush (100, 30) then
  (100, 25); assert `_recompute_auto_compact` called once total.
- `test_height_only_resize_calls_pane_on_geom_change` — flush (100, 30) then
  (100, 25); assert `_pane_manager.on_resize` called twice total (height
  changed so `geom_changed=True` on the second flush) and
  `_recompute_auto_compact` called once total (width unchanged).
- `test_width_only_resize_runs_auto_compact` — flush (100, 30) then (80, 30);
  assert `_recompute_auto_compact` called twice.
- `test_unchanged_resize_skips_geom_steps` — flush (100, 30) twice; assert
  `_apply_min_size_overlay` called exactly 1 time (not 2) and
  `_pane_manager.on_resize` called exactly 1 time (not 2). `_maybe_reload_emoji`
  call count is not asserted here (cell-px independent, may fire each flush).
- `test_emoji_reload_runs_each_flush` — orthogonal to (w, h); fire two
  identical flushes, assert `_maybe_reload_emoji` invoked twice.
- `test_hard_floor_compact_only_on_width_change` — flush (80, 30) then
  (25, 30) to trigger width change below 30; assert `self.compact` is `True`
  after second flush. Then flush (25, 20) (height-only); assert the
  `self.compact = True` assignment is not executed again (mock the attribute
  setter and assert it is called exactly once total across all three flushes).
- `test_last_flushed_size_updates` — flush (100, 30); assert
  `_last_flushed_size == (100, 30)`.
- `test_init_sentinel_is_negative_one` — fresh `HermesApp`, assert
  `_last_flushed_size == (-1, -1)` so first real flush always wins
  `width_changed`.

---

## Implementation order

1. **RZ-APP-H4** first — pure logging fix, smallest blast radius, unblocks
   debugging of any subsequent regression.
2. **RZ-APP-L6** — geometry gating, depends on H4's safe-return path.
3. **RZ-APP-H1** — comment-only, last (cosmetic).

---

## Test file layout

```python
# tests/tui/test_resize_app_flush.py

class TestDebounceDocumentation: ...    # 2 tests (H1)
class TestFlushExceptionLogging: ...    # 3 tests (H4)
class TestFlushGeometryGate: ...        # 9 tests (L6)
# Total: 14 tests
```

All tests set `_pending_resize` directly on a patched/stubbed `HermesApp`
instance; no Pilot run required. `_pane_manager`, `_emoji_registry`, and the
four step methods are mocked via `unittest.mock.patch.object`. Tests in
`TestFlushGeometryGate` must also set `_last_flushed_size` on the stub (added
by RZ-APP-L6); `TestFlushExceptionLogging` tests run against the H4 fix only
and should initialize `_last_flushed_size = (-1, -1)` on the stub to avoid
`AttributeError` if L6 is applied first.
