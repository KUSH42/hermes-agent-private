# Spec TDB-B: Thread Safety Fixes
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-CA-3, H-CA-4, H-AN-2, H-AN-4, M-CA-8

---

## Problem

Four independent thread-safety / lifecycle violations that can corrupt counters,
corrupt rendering buffers, or leak timers into dead widgets:

1. **H-CA-3 / H-CA-4** — `services/io.py:193`: `write_output` runs from worker
   threads. It increments `app._io_dropped_chunks_this_turn` (line 193) from
   the worker without synchronization. The same counter is read and reset on the
   event loop (`consume_output`, lines 73 and 96). Additionally, lines 175, 179,
   and 181 read the Textual reactives `app.status_output_dropped` and
   `app.status_output_pressure` off-loop. `int +=` is not atomic under PyPy or
   future CPython; reactive reads off-loop bypass Textual's thread-safety
   guarantees.

   Note: line 222 in `flush_output` also increments the counter, but that
   increment executes inside `_send_flush`, a coroutine scheduled via
   `asyncio.run_coroutine_threadsafe` that runs **on** the event loop — it is
   already safe and is not part of this fix.

2. **H-AN-2** — `sdf_morph.py:194-207`: Module-level `_mask_canvas_cache` (line
   194) is a single `BrailleCanvas` shared across all `SDFMorphEngine` instances.
   Two SDF engines (e.g. splash + drawbraille overlay) running concurrently both
   call `canvas._chars.clear()` then `canvas.set(...)` in `_mask_to_canvas`
   without synchronization, corrupting frames.

3. **H-AN-4** — `character_pacer.py:127`: `_start_timer` calls
   `app.set_interval(1 / 60, self._tick)` — the timer is owned by the App
   lifecycle. If a widget that holds a `CharacterPacer` unmounts before calling
   `pacer.stop()` (or before `ManagedTimerMixin.on_unmount` fires), the 60 Hz
   `_tick` continues firing and `_on_reveal` (a bound method on the dead widget)
   is called every 16 ms. Both `WriteFileBlock` (`write_file_block.py:104`) and
   `ExecuteCodeBlock` (`execute_code_block.py:153`) create pacers and register
   them with `ManagedTimerMixin._register_pacer`, which stops them on
   `on_unmount`. The leak occurs only when a widget does **not** use
   `ManagedTimerMixin`, or when `on_unmount` is bypassed. The safe fix is a
   guard inside `_tick` itself.

4. **M-CA-8** — `io_boundary.py:54`: `_live_child_pids: set[int] = set()` is
   module-level. Tests that instantiate multiple `HermesApp` instances share this
   set; a `cancel_all()` call in one instance can SIGTERM children spawned by
   another.

---

## Success Criteria

- `_io_dropped_chunks_this_turn` increment at `io.py:193` is protected by a
  `threading.Lock`; the event-loop reset path does not acquire the lock.
- Off-loop reads of `status_output_dropped` / `status_output_pressure` in
  `write_output` are replaced by reads of plain `threading.Event`-backed bools
  that the reactive watchers mirror.
- `_mask_canvas_cache` is removed from module scope; each `SDFMorphEngine`
  instance owns its own canvas via `self._mask_canvas`; the module-level
  `_mask_to_canvas` function is replaced by an instance method.
- `CharacterPacer._tick` guards against a dead owner widget via a stored weakref;
  if the widget is no longer mounted, `_tick` calls `self.stop()` and returns
  immediately.
- `io_boundary.reset_module_state_for_testing()` exists and clears
  `_live_child_pids`; test conftest calls it in teardown.
- `test_invariants.py` green; no regressions.

---

## Issues Catalogue

### B-1 (HIGH) — Unsynchronized _io_dropped_chunks_this_turn counter

**File:** `hermes_cli/tui/services/io.py`  
**Lines:** 193 (worker-thread increment), 175/179/181 (off-loop reactive reads)

**Problem:**
- Line 193 in `write_output` (runs on a worker thread): `app._io_dropped_chunks_this_turn += 1`. `consume_output` (event loop) resets it at lines 73 and 96. Under PyPy or future CPython, concurrent `+=` is a data race.
- Lines 175, 179, 181: direct reads of `app.status_output_dropped` and `app.status_output_pressure` from the worker thread. Textual reactives are not safe to read off the event loop.

**Fix — counter increment (line 193 only):**

Add a lock to `HermesApp.__init__` in `hermes_cli/tui/app.py`. Search for
`_io_dropped_chunks_this_turn` in `app.py` to find its initialization line; add
`self._io_dropped_lock = threading.Lock()` immediately after it:
```python
# app.py — immediately after the line that sets self._io_dropped_chunks_this_turn = 0:
self._io_dropped_lock = threading.Lock()
```

Replace the increment at `io.py:193`:
```python
# Before:
app._io_dropped_chunks_this_turn += 1

# After:
with app._io_dropped_lock:
    app._io_dropped_chunks_this_turn += 1
```

The event-loop reset path (lines 73 and 96 in `consume_output`) must **not** acquire the lock — it runs on the event loop and is never concurrent with itself.

**Fix — off-loop reactive reads (lines 175, 179, 181):**

Add two plain `threading.Event` instances to `HermesApp.__init__` in `app.py`,
immediately after the `_io_dropped_lock` declaration added above:
```python
# app.py — immediately after self._io_dropped_lock:
self._io_dropped_event = threading.Event()    # mirrors status_output_dropped
self._io_pressure_event = threading.Event()   # mirrors status_output_pressure
```

Add reactive watchers on `HermesApp` in `app.py` (reactive `watch_*` methods must
live on the class that owns the reactive — they cannot live in `IOService`):
```python
def watch_status_output_dropped(self, val: bool) -> None:
    if val:
        self._io_dropped_event.set()
    else:
        self._io_dropped_event.clear()

def watch_status_output_pressure(self, val: bool) -> None:
    if val:
        self._io_pressure_event.set()
    else:
        self._io_pressure_event.clear()
```

Replace reads in `write_output` (`io.py` lines 175, 179, 181):
```python
# Before (line 175):
if app.status_output_dropped:
# After:
if app._io_dropped_event.is_set():

# Before (line 179):
if not app.status_output_pressure and qsize >= maxsize * 3 // 4:
# After:
if not app._io_pressure_event.is_set() and qsize >= maxsize * 3 // 4:

# Before (line 181):
elif app.status_output_pressure and qsize < maxsize // 2:
# After:
elif app._io_pressure_event.is_set() and qsize < maxsize // 2:
```

**Caller audit:** `app.py` must import `threading` at the top if it does not already. No other callers read `_io_dropped_chunks_this_turn` or the new events outside `io.py` and `app.py`.

**Test:** `test_io_dropped_counter_thread_safe` in `tests/tui/test_io_service.py` —
mock `app._output_queue` to always raise `asyncio.QueueFull`; spawn 50 threads each calling `write_output` once; assert `app._io_dropped_chunks_this_turn == 50`.

---

### B-2 (HIGH) — SDF morph shared global canvas

**File:** `hermes_cli/tui/sdf_morph.py`  
**Lines:** 194–207 (module-level cache and `_mask_to_canvas` function), 354 (call site in `_render_frame`)

**Problem:** `_mask_canvas_cache` at line 194 is a single `BrailleCanvas` instance (no size tracking). When two `SDFMorphEngine` instances call `_mask_to_canvas` concurrently, both execute `canvas._chars.clear()` followed by `canvas.set(...)` on the same object, corrupting one or both frames. `BrailleCanvas` has `__slots__ = ("_chars",)` — no `width` or `height` attributes exist.

**Fix:**

1. Delete lines 194–207 (the module-level `_mask_canvas_cache` declaration and the entire `_mask_to_canvas` module-level function).

2. Add `self._mask_canvas: BrailleCanvas | None = None` to `SDFMorphEngine.__init__` (after line 266, alongside other instance attributes):
```python
self._mask_canvas: "BrailleCanvas | None" = None
```

3. Add an instance method `_mask_to_canvas` to `SDFMorphEngine` (insert before `_render_frame`):
```python
def _mask_to_canvas(self, mask: "np.ndarray", dot_w: int, dot_h: int) -> str:
    """Convert boolean dot mask to braille frame string. Instance-scoped; not shared."""
    from hermes_cli.tui.braille_canvas import BrailleCanvas
    if self._mask_canvas is None:
        self._mask_canvas = BrailleCanvas()
    canvas = self._mask_canvas
    canvas._chars.clear()
    ys, xs = np.where(mask[:dot_h, :dot_w])
    for x, y in zip(xs.tolist(), ys.tolist()):
        canvas.set(x, y)
    return canvas.frame()
```

   Note: `BrailleCanvas()` takes no constructor arguments. The size check from the
   spec's earlier draft is not needed — `_chars.clear()` resets state regardless of
   prior size. The vectorized `np.where` path is preserved for performance.

4. Update the call site at `sdf_morph.py:354` in `_render_frame`:
```python
# Before:
frame = _mask_to_canvas(mask, dot_w, dot_h)

# After:
frame = self._mask_to_canvas(mask, dot_w, dot_h)
```

**Deletion checklist:**
- Line 194: `_mask_canvas_cache: "BrailleCanvas | None" = None` — delete.
- Lines 196–207: the `_mask_to_canvas` module-level function — delete entirely.
- No `_mask_canvas_cache_size` variable exists in the source; nothing to delete for that name.

**Test:** `test_sdf_concurrent_instances` in `tests/tui/test_anim_overlay.py` — bake
two `SDFMorphEngine` instances with distinct single-char text; alternately call each
instance's `_mask_to_canvas` with a synthetic boolean mask; assert `id(engine_a._mask_canvas) != id(engine_b._mask_canvas)` (canvases are separate objects).

---

### B-3 (HIGH) — CharacterPacer timer fires after owner widget unmounts

**File:** `hermes_cli/tui/character_pacer.py`  
**Line:** 127 (`app.set_interval(1 / 60, self._tick)`)

**Problem:** The timer is scheduled on the App, not the widget. `ManagedTimerMixin.on_unmount` correctly calls `pacer.stop()` for widgets that use it (both `WriteFileBlock` and `ExecuteCodeBlock` use `_register_pacer`). However, if a future caller creates a `CharacterPacer` without `ManagedTimerMixin`, or if `on_unmount` is bypassed, the 60 Hz `_tick` continues firing and `_on_reveal` is invoked on the dead widget.

**Fix — guard inside `_tick` (no call-site changes required):**

`CharacterPacer.__init__` already accepts `app` but not `owner_widget`. Rather than refactoring all call sites, add an `owner_widget` optional parameter and a weakref guard inside `_tick`:

1. Add `owner_widget` parameter to `CharacterPacer.__init__` (after `app`, before
   `clock`). The full updated signature and the new `_owner_widget_ref` initialization
   (add after `self._app` is set):
```python
def __init__(
    self,
    cps: int,
    on_reveal: Callable[[str], None],
    app: object | None = None,
    owner_widget: object | None = None,
    clock: Callable[[], float] | None = None,
) -> None:
    # ... existing body unchanged, then add:
    try:
        self._owner_widget_ref = weakref.ref(owner_widget) if owner_widget is not None else None
    except TypeError:
        # Not all objects support weak references (e.g. MagicMock in tests)
        self._owner_widget_ref = (lambda: owner_widget) if owner_widget is not None else None
```

   The `clock` parameter must be kept as the last parameter; the existing default
   `clock: Callable[[], float] | None = None` is unchanged.

2. Add an early-exit guard at the top of `_tick`:
```python
def _tick(self) -> None:
    if self._owner_widget_ref is not None:
        w = self._owner_widget_ref()
        if w is None or not getattr(w, "is_mounted", True):
            self.stop()
            return
    ...  # rest of _tick unchanged
```

3. Update both existing call sites to pass `owner_widget=self`:
   - `hermes_cli/tui/write_file_block.py:104–108` — add `owner_widget=self` to the `CharacterPacer(...)` constructor call.
   - `hermes_cli/tui/execute_code_block.py:153–158` — add `owner_widget=self` to the `CharacterPacer(...)` constructor call.

**Caller audit:** `managed_timer_mixin.py:23` references `CharacterPacer(...)` only in a docstring comment — no production call site there. No other `CharacterPacer` instantiation sites exist in `hermes_cli/tui/` (confirmed by grep). All test call sites that pass `clock` use `clock=clock` (keyword form), so inserting `owner_widget` before `clock` in the signature does not break any existing call sites. Existing tests that omit `owner_widget` receive `None` by default; the `_tick` guard skips when `_owner_widget_ref is None`, so their behavior is unchanged.

**Note:** The existing `ManagedTimerMixin`-based stop path remains; the `_tick` guard is a second line of defense. `CharacterPacer` is not a widget and cannot have `on_unmount` — the guard in `_tick` is the correct pattern.

**Test:** `test_character_pacer_stops_on_owner_unmount` in `tests/tui/test_animation.py`:
- Create a `MagicMock` owner with `is_mounted = False`.
- Create a `CharacterPacer(cps=60, on_reveal=mock_reveal, app=mock_app, owner_widget=mock_owner)`.
- Call `_tick()` directly (no real Textual app needed).
- Assert `mock_reveal` was not called and `self._timer` is None (stop was called).

---

### B-4 (MED) — Module-level _live_child_pids leaks between test instances

**File:** `hermes_cli/tui/io_boundary.py`  
**Line:** 54 (`_live_child_pids: set[int] = set()`)

**Problem:** `_live_child_pids` and `_pids_lock` (line 55) are module-level. Tests that create multiple `HermesApp` instances in the same process share the set; `cancel_all()` for one instance may SIGTERM subprocesses owned by another.

**Fix:** Keep the module-level set (cross-instance pid tracking is intentional in production — `cancel_all` is only called once on teardown). Add a test-only reset function to clear cross-test contamination:

```python
# io_boundary.py — add after _pids_lock declaration (after line 55):

def reset_module_state_for_testing() -> None:
    """Clear the module-level pid set between test instances.

    Call from a test fixture teardown to prevent pid cross-contamination.
    Must not be called in production code.
    """
    with _pids_lock:
        _live_child_pids.clear()
```

Add a call to `reset_module_state_for_testing()` in `tests/tui/conftest.py` as an
autouse fixture teardown:
```python
import pytest
from hermes_cli.tui.io_boundary import reset_module_state_for_testing

@pytest.fixture(autouse=True)
def _reset_io_boundary():
    yield
    reset_module_state_for_testing()
```

**Note:** The spec header for this fix previously said "move to class-level" — that
framing was incorrect. The actual fix keeps the set module-level (production behavior
is unchanged) and only adds the reset hook for tests.

**Conftest target:** `tests/tui/conftest.py` (project-wide TUI test conftest). If that
file does not exist, create it with only the fixture above.

**Test:** `test_pid_set_isolation` in `tests/tui/test_io_boundary.py`:
- Call `reset_module_state_for_testing()`.
- Manually add a fake pid (e.g. `_live_child_pids.add(99999)`) using the module-level set imported directly.
- Call `reset_module_state_for_testing()` again.
- Assert `_live_child_pids` is empty.

---

## Implementation Order

Dependencies and ordering constraints:

1. **B-2** first — delete the module-level `_mask_to_canvas` and update `sdf_morph.py:354`
   as a single atomic commit (delete function + add instance method + update call site).
2. **B-1** — add `_io_dropped_lock` and `_io_dropped_event`/`_io_pressure_event` to
   `app.py`; update `io.py:193` and lines 175/179/181; add reactive watchers. Requires
   `app.py` changes before `io.py` changes in the same session.
3. **B-3** — add `owner_widget` parameter to `CharacterPacer.__init__`; add guard in
   `_tick`; update two call sites (`write_file_block.py`, `execute_code_block.py`).
4. **B-4** — add `reset_module_state_for_testing()` to `io_boundary.py`; update or
   create `tests/tui/conftest.py`.

B-2 and B-1 are independent of each other but both must be complete before their
respective tests are written. B-3 and B-4 are fully independent.

---

## Tests Required

| Test | File | Key assertion |
|---|---|---|
| `test_io_dropped_counter_thread_safe` | `tests/tui/test_io_service.py` | 50 concurrent `write_output` calls produce `_io_dropped_chunks_this_turn == 50` |
| `test_sdf_concurrent_instances` | `tests/tui/test_anim_overlay.py` | `id(engine_a._mask_canvas) != id(engine_b._mask_canvas)` |
| `test_character_pacer_stops_on_owner_unmount` | `tests/tui/test_animation.py` | `_tick` does not call `on_reveal` when `owner.is_mounted == False`; `_timer` is None |
| `test_pid_set_isolation` | `tests/tui/test_io_boundary.py` | `_live_child_pids` empty after `reset_module_state_for_testing()` |

**No new invariant gates needed** (these are correctness fixes, not vocabulary/contract changes).
