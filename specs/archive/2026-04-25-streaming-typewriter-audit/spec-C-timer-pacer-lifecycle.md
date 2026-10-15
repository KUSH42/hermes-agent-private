# Streaming Pipeline — Timer / Pacer Lifecycle Unification Spec

**Status:** APPROVED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** H8, H9, H10, M7, M8, L4, L9, L10 from `docs/audit_streaming_typewriter_2026-04-25.md`
**Test file:** `tests/tui/test_timer_pacer_lifecycle.py`
**Estimated tests:** 25

---

## Summary

Eight defects on the timer / pacer lifecycle, all variants of the same underlying class:
each widget owns its own timer/pacer with ad-hoc start/stop logic, no shared base.
Cadence drift (H8), init-race drops (H9), missing lock-sharing across redraws (H10),
unmount-mid-stream timer leaks (M7), activate-without-deactivate orphans (M8), and three
lower-severity polish items. The fix is a `ManagedTimerMixin` that widgets opt into,
plus deadline-based `CharacterPacer`. This is the riskiest spec in the set — land last.

---

## H8 — CharacterPacer cadence drift on burst

### Problem

`hermes_cli/tui/widgets/renderers.py:480-492`: `_drain_chars` burst-compensates by
draining up to `burst*2` chars with `await asyncio.sleep(0)`. Under sustained fast
streaming, the next tick re-enters before any real delay elapses → visible acceleration,
not the configured cps.

### Fix

Switch to deadline-based scheduling. Pacer tracks `next_emit_at: float` (monotonic).
Each tick:

```python
async def _drain_chars(self):
    if self._cps <= 0:
        return  # no-op pacer; caller buffers pre-mount chunks directly
    interval = 1.0 / self._cps
    next_emit = time.monotonic()
    while not self._stopped:
        now = time.monotonic()
        if now < next_emit:
            await asyncio.sleep(next_emit - now)
            continue
        # Emit one char (or empty buffer entirely; either policy explicit).
        ch = await self._char_queue.get()
        self._buf.append(ch)
        if self._refresh_target is not None:
            self._refresh_target.refresh()
        next_emit += interval
        # After advancing one interval, if now is still >2 intervals ahead of next_emit
        # (i.e., emission was scheduled 3+ intervals ago), we are in a runaway-catch-up
        # scenario. Reset to avoid bursting through the entire backlog.
        if now - next_emit > 2 * interval:
            next_emit = now + interval
```

This guarantees:

1. Steady cadence regardless of arrival rate.
2. Bounded catch-up after stalls (no thundering herd).
3. No `sleep(0)` accelerator path.

All pacer tests use an injected fake `time.monotonic` clock (passed via `clock=` kwarg or monkeypatched) so "pausing" or "advancing" time is deterministic.

### Tests (4)

- `test_pacer_cadence_steady_under_burst` — advance fake clock by 0.1s while feeding 1000 chars at cps=120; assert total emit duration (fake clock ticks consumed) ≥ ~8.3s ± 5%.
- `test_pacer_cadence_steady_under_starvation` — feed 1 char every 100ms via fake clock; assert pacer emits each char within 1 interval of arrival with no queued-up burst.
- `test_pacer_recovers_from_stall` — using fake clock: advance 5s without feeding; then feed 50 chars; assert pacer emits char 1 immediately, char 2 after exactly 1 interval (not a burst dump), and char 1's emission resets `next_emit` to `now + interval`.
- `test_pacer_cps_zero_does_not_emit` — construct `CharacterPacer(cps=0, ...)`; call `_drain_chars`; assert it returns without entering the while loop and emits nothing.

---

## H9 — CharacterPacer init race in WriteFileBlock

### Problem

`hermes_cli/tui/write_file_block.py:72-101` constructs pacer in `on_mount` after
extractor allocation. `feed_delta` may be called from streaming thread before `on_mount`
completes; `self._pacer is None` → `feed_delta` returns early at line 156, content
silently dropped.

### Fix

`CharacterPacer` is not pre-allocated as a no-op object. Instead, the widget itself owns
the pre-mount buffer:

```python
def __init__(self, ...):
    super().__init__(...)
    self._pacer: CharacterPacer | None = None
    self._pre_mount_chunks: list[str] = []

def feed_delta(self, chunk: str) -> None:
    if self._pacer is not None:
        self._pacer.feed(chunk)
    else:
        self._pre_mount_chunks.append(chunk)

async def on_mount(self):
    real = CharacterPacer(cps=self._cps, refresh_target=self)
    self._pacer = real
    real.start()
    for chunk in self._pre_mount_chunks:
        real.feed(chunk)
    self._pre_mount_chunks.clear()
```

This keeps buffer ownership on the widget (not on the pacer), avoids any `cps=0` no-op
special-casing in `CharacterPacer`, and eliminates silent drops.

`ExecuteCodeBlock` has the same race at `hermes_cli/tui/execute_code_block.py` — its
pacer is also constructed in `on_mount`. Apply the identical `feed_delta` guard and
`_pre_mount_chunks` buffer there. The exact line range for the `on_mount` pacer
construction should be confirmed against the current file before implementation; the
pattern is the same (pacer not present until after mount, `feed_delta` callable
before).

### Tests (3)

- `test_feed_delta_before_mount_buffers_then_drains` — call `feed_delta` 5 times before mount; mount; assert all 5 chunks visible after pacer drains.
- `test_feed_delta_after_mount_uses_real_pacer` — happy path regression guard.
- `test_pre_mount_buffer_cleared_after_drain` — assert `_pre_mount_chunks` empty after on_mount completes.

---

## H10 — `_LabelLine` lock not shared across redraws

### Problem

`hermes_cli/tui/widgets/thinking.py:419` allocates `threading.Lock()` and passes it into
the STARTED-phase `_LabelLine`. Line 448 (WORKING-phase swap) allocates a **new** Lock
instead of forwarding the original. Stream-effects renderer thread races against the
redraw with no real mutual exclusion.

### Fix

Store the lock on the widget instance once, reuse for every `_LabelLine`. Initialize in
`__init__` so `activate` never hits `AttributeError`:

```python
def __init__(self, ...):
    super().__init__(...)
    self._effects_lock: threading.Lock | None = None  # allocated lazily on first activate

# activate is async because M8 requires awaiting _stop_all_managed at the top
async def activate(self, ...):
    if self._effects_lock is None:
        self._effects_lock = threading.Lock()
    started = _LabelLine(..., _lock=self._effects_lock)
    ...
    working = _LabelLine(..., _lock=self._effects_lock)  # same instance
```

Reset `self._effects_lock = None` only on full deactivate (when widget is unmounted or a
new activation cycle begins from a clean state).

### Tests (2)

- `test_label_line_lock_shared_across_redraws` — activate, swap STARTED→WORKING; assert `started._lock is working._lock`.
- `test_label_line_lock_serializes_concurrent_writes` — drive `set_label` from one thread and reveal-tick from another; assert no torn frame (Rich text rebuild is atomic).

---

## M7 — Reveal/cancel timer leak on interrupt

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:264-276` `on_unmount` stops `_render_timer`,
`_spinner_timer`, `_duration_timer`, but WriteFileBlock and ExecuteCodeBlock each own a
CharacterPacer whose internal `app.set_interval` timer is only stopped in `complete()`.
Interrupt before complete → orphan timer fires until app teardown.

### Fix (the structural one — feeds M8, L4, L9, L10 too)

Introduce `ManagedTimerMixin`. **This is the canonical final form** — L4 refines
idempotency within the same structure; both sections use the same list-of-dicts layout:

```python
class ManagedTimerMixin:
    """Tracks every timer/pacer the widget owns; on_unmount stops them all."""

    def _register_timer(self, timer):
        self._managed_timers = getattr(self, "_managed_timers", [])
        entry = {"timer": timer, "stopped": False}
        self._managed_timers.append(entry)
        return timer  # return original so `self._timer = self._register_timer(...)` works

    def _register_pacer(self, pacer):
        self._managed_pacers = getattr(self, "_managed_pacers", [])
        entry = {"pacer": pacer, "stopped": False}
        self._managed_pacers.append(entry)
        return pacer

    async def _stop_all_managed(self):
        for entry in getattr(self, "_managed_timers", []):
            if not entry["stopped"]:
                try:
                    entry["timer"].stop()
                    entry["stopped"] = True
                except Exception:
                    _log.debug("managed timer stop failed", exc_info=True)
        for entry in getattr(self, "_managed_pacers", []):
            if not entry["stopped"]:
                try:
                    entry["pacer"].stop()
                    entry["stopped"] = True
                except Exception:
                    _log.debug("managed pacer stop failed", exc_info=True)
        self._managed_timers = []
        self._managed_pacers = []

    async def on_unmount(self):
        await self._stop_all_managed()
        if hasattr(super(), "on_unmount"):
            await super().on_unmount()
```

Adopt in: `LiveLineWidget`, `ThinkingWidget`, `WriteFileBlock`, `ExecuteCodeBlock`,
`StreamingToolBlock`. Each replaces ad-hoc `self._timer = ...` with
`self._timer = self._register_timer(...)`.

### Tests (5)

- `test_managed_timer_stopped_on_unmount` — register two timers; unmount; assert both stopped.
- `test_managed_pacer_stopped_on_unmount` — register pacer; unmount; assert `pacer.stop` called.
- `test_unmount_does_not_raise_on_already_stopped_timer` — stop a timer manually; unmount; assert no exception, debug log captured (idempotent).
- `test_streaming_tool_block_pacer_stopped_on_interrupt` — mount, feed partially, unmount mid-stream (no complete); assert pacer's internal timer is stopped, no callbacks fire after unmount.
- `test_managed_lists_cleared_after_unmount` — register, unmount; assert `_managed_timers` and `_managed_pacers` are empty.

---

## M8 — ThinkingWidget activate-without-deactivate orphans timer

### Problem

`hermes_cli/tui/widgets/thinking.py:307-318`: `activate` checks `_timer is not None` but
doesn't enforce mode/state consistency. Calling `activate` twice without intervening
`deactivate` orphans the previous timer.

### Fix

Inside the mixin from M7: timers registered through `_register_timer` are stopped at the
top of `activate`:

```python
async def activate(self, ...):
    await self._stop_all_managed()  # idempotent reset
    self._timer = self._register_timer(self.set_interval(...))
```

**Signature change required:** `activate` becomes `async def`. Audit all call sites —
non-awaited calls will silently return the coroutine object instead of running it.
grep: `\.activate(` in `thinking.py` consumers (app.py, services, any test that calls it
synchronously).

### Tests (2)

- `test_activate_twice_without_deactivate_one_timer_alive` — call `activate` twice; assert exactly one entry in `_managed_timers`.
- `test_activate_after_deactivate_starts_clean` — activate, deactivate, activate; assert one timer alive, prior ones stopped.

---

## L4 — `StreamingToolBlock.complete` double-stops timers

### Problem

`tool_blocks/_streaming.py:283-287`: `complete` stops timers that `replace_body_widget`
(`:619-621`) already stopped. Double-stop is silent but redundant.

### Fix

`complete` retains its explicit timer halts — those stop rendering immediately before the
widget unmounts. Replace the ad-hoc `.stop()` calls in `complete` with a single call to
`await self._stop_all_managed()` (from M7's mixin). Because `_stop_all_managed` marks
each entry as `stopped=True`, the subsequent `on_unmount → _stop_all_managed()` pass skips
all already-stopped entries. Double-stop eliminated without removing any stop call.

No new pseudocode needed — the canonical mixin definition is in M7 above.

### Tests (1)

- `test_complete_then_unmount_stops_timer_once` — `complete` (via `_stop_all_managed`), then `on_unmount`; assert each timer's `.stop()` called exactly once across the lifecycle.

---

## L9 — `flush_live` deactivate vs reveal-drain race

### Problem

`hermes_cli/tui/widgets/__init__.py:413-444`: `flush_live` calls `tw.deactivate` (which
schedules timer stop) then `live.flush` (which drains queue). If deactivate is slow, the
drainer can still emit chars after the thinking state machine transitioned.

### Fix

Await the deactivate to settle before flushing live:

```python
async def flush_live(self):
    tw = self.query_one(ThinkingWidget)
    await tw.deactivate()  # returns only when managed timers are stopped (M7 mixin)
    await self.query_one(LiveLineWidget).flush()
```

`deactivate` returns only when its managed timers are stopped (covered by M7 mixin).

**Signature change required:** if `ThinkingWidget.deactivate` is currently `def deactivate`
(synchronous), it must be converted to `async def deactivate`. Audit all call sites before
landing — any non-awaited call will silently return the coroutine object instead of
running it. grep: `\.deactivate()` in the widget and its consumers.

### Tests (2)

- `test_flush_live_deactivates_thinking_first` — instrument both; assert `deactivate` returns before `live.flush` starts.
- `test_flush_live_no_late_chars_after_deactivate` — drive interleaving; assert no char is appended to live buffer after thinking state shows DEACTIVATED.

---

## L10 — `reveal_lines` runs on possibly-unmounted ExecuteCodeBlock OutputSection

### Problem

`hermes_cli/tui/execute_code_block.py:527-531`: `reveal_lines` writes to the output
section without checking mount state. During collapse/expand cycles, renders can apply to
an invisible section.

### Fix

Guard with `is_mounted`:

```python
def reveal_lines(self, lines):
    if not self.is_mounted:
        _log.debug("reveal_lines on unmounted block; dropping %d lines", len(lines))
        return
    ...
```

Cache log handle in `on_mount`; clear in `on_unmount` (covered by M7's mixin storage if we
register the cached handle there as a managed resource — but explicit clear is fine).

### Tests (2)

- `test_reveal_lines_on_unmounted_block_drops_with_log` — call `reveal_lines` on an unmounted block; assert no exception, debug log captured.
- `test_reveal_lines_on_mounted_block_writes` — happy path regression.

---

## Implementation order

This spec is large. Land in this order:

1. **Phase 1 — pacer correctness:** H8, H9 (rewrite CharacterPacer). Lands first because all later phases depend on a correct pacer.
2. **Phase 2 — mixin:** introduce `ManagedTimerMixin` with full test coverage but adopt in **only one** widget (LiveLineWidget). Land. Verify in production.
3. **Phase 3 — adopt:** roll out mixin to ThinkingWidget, WriteFileBlock, ExecuteCodeBlock, StreamingToolBlock. Each gets its own commit. Tests stay isolated per widget.
4. **Phase 4 — H10 + M8 + L4 + L9 + L10:** final polish, all small, sit on top of mixin.

Do not bundle phases 1 + 2 — pacer rewrite has its own risk surface and the mixin should
be reviewable independently.

---

## TestPacerSmokeAcrossWidgets — cross-widget integration tests (4)

These smoke tests verify that the mixin + pacer adoption is correct for each widget that
registers timers/pacers. They do not test internal mechanics (covered by unit tests above)
— they test mount/unmount lifecycle from the outside.

- `test_liveline_widget_no_timer_after_unmount` — mount `LiveLineWidget`, start blink timer, unmount; assert no timer callback fires after unmount (use `app.set_interval` mock to confirm stop was called).
- `test_writefile_block_pacer_no_emit_after_unmount` — mount `WriteFileBlock`, feed 10 chars (triggering real pacer), unmount before drain completes; assert `CharacterPacer.stop` called and no emit callback fires post-unmount.
- `test_execute_code_block_pacer_no_emit_after_unmount` — same as above but for `ExecuteCodeBlock`.
- `test_thinking_widget_timer_no_fire_after_unmount` — mount `ThinkingWidget`, call `activate`, unmount while active; assert `set_interval` handle stopped and no tick callback fires after unmount.

---

## Test file layout

```python
# tests/tui/test_timer_pacer_lifecycle.py

class TestH8PacerCadence: ...                  # 4 tests
class TestH9PacerInitRace: ...                 # 3 tests
class TestH10LabelLineLock: ...                # 2 tests
class TestM7ManagedTimerMixin: ...             # 5 tests
class TestM8ActivateWithoutDeactivate: ...     # 2 tests
class TestL4CompleteDoubleStop: ...            # 1 test
class TestL9FlushLiveOrdering: ...             # 2 tests
class TestL10RevealLinesGuard: ...             # 2 tests
class TestPacerSmokeAcrossWidgets: ...         # 4 tests (one per widget that adopted)
# Total: 25 tests
```

Pacer tests use `time.monotonic` mocking via fake clock. Widget tests use `run_test` /
`pilot` for mount/unmount lifecycle.
