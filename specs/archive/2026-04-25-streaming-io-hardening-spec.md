# Streaming — IO Queue Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** L1 (silent drop, no log), M2 (flush sentinel drop), M3 (backpressure design)
**Test file:** `tests/tui/test_streaming_io_hardening.py`
**Estimated tests:** 18

---

## Summary

`IOService` (`services/io.py`) has three related gaps: drops from a full
`_output_queue` are recorded in the perf probe but never logged, so operators see
no warning in the log file; the flush sentinel (`None`) can be silently discarded
when the queue is full, leaving the `ResponseFlowEngine._partial` buffer unconsumed
and the turn's trailing content uncommitted; and there is no upstream throttle
signal, leaving the CLI writer to blindly drop.  This spec fixes the first two
completely and converts the third from silent drop to a documented, observable
design decision with a soft-pressure metric.

---

## L1 — Drop silently, no log entry

### Problem

`io.py:132–135`: when `_output_queue` is full, `QueueFull` is caught, the drop is
counted via `_queue_probe.record_drop()`, and `status_output_dropped = True` is
set. No `logger.warning` is emitted, so the log file contains no record of the
data loss.

```python
except asyncio.QueueFull:
    from hermes_cli.tui.perf import _queue_probe
    _queue_probe.record_drop()
    app.status_output_dropped = True
```

### Fix

Add a `logger.warning` call in the `QueueFull` handler.  Rate-limit to one
warning per continuous drop-run (not once per dropped chunk) using the existing
`status_output_dropped` flag as a "already warned" gate.

```python
except asyncio.QueueFull:
    from hermes_cli.tui.perf import _queue_probe
    _queue_probe.record_drop()
    if not app.status_output_dropped:
        logger.warning(
            "IOService.write_output: output queue full (maxsize=%d); "
            "chunks will be dropped until consumer catches up",
            app._output_queue.maxsize,
        )
    app.status_output_dropped = True
```

The existing `status_output_dropped = False` reset (line 131, on successful
enqueue) already clears the gate, so the next drop-run after recovery will log
again.

### Tests (4)

- `test_drop_logs_warning_on_first_drop` — fill queue, call `write_output`; asserts
  `logger.warning` called once with "output queue full"
- `test_drop_no_duplicate_warning_on_consecutive_drops` — two consecutive drops;
  `logger.warning` called exactly once (gate prevents re-warn)
- `test_drop_warning_resets_after_success` — drop, then successful enqueue, then
  another drop; `logger.warning` called twice total (once per drop-run)
- `test_no_warning_on_success` — successful enqueue does not call `logger.warning`

---

## M2 — Flush sentinel (`None`) dropped silently when queue full

### Problem

`io.py:139–152`: `flush_output()` uses `put_nowait(None)` and silently swallows
`QueueFull`.  If the queue is saturated at turn end (common when the model produced
many rapid chunks), the sentinel never arrives.  `consume_output()` never sees
`None`, so `ResponseFlowEngine.flush()` and `OutputPanel.flush_live()` are never
called for that turn.  The engine's `_partial` line, any open code block, and the
end-of-turn scroll are all skipped.

```python
except (asyncio.QueueFull, RuntimeError):
    pass  # sentinel silently dropped
```

### Fix

Replace `put_nowait` in `flush_output()` with an async coroutine that retries once
after yielding to the event loop, giving the consumer a chance to drain one item.
Schedule the coroutine via `asyncio.run_coroutine_threadsafe` (safe from the
worker thread; fine for the event-loop thread too).

```python
def flush_output(self) -> None:
    """Thread-safe: send flush sentinel; retries once if queue is transiently full."""
    app = self.app
    if app._event_loop is None:
        return

    async def _send_flush() -> None:
        try:
            app._output_queue.put_nowait(None)
        except asyncio.QueueFull:
            # Consumer is behind — yield one tick, then retry.
            await asyncio.sleep(0)
            try:
                app._output_queue.put_nowait(None)
            except asyncio.QueueFull:
                logger.warning(
                    "IOService.flush_output: sentinel dropped after retry "
                    "(queue maxsize=%d); turn flush will be skipped",
                    app._output_queue.maxsize,
                )

    try:
        asyncio.run_coroutine_threadsafe(_send_flush(), app._event_loop)
    except RuntimeError:
        pass
```

This replaces both the `_CPYTHON_FAST_PATH` branch and the `call_soon_threadsafe`
branch with a single path.  The CPython fast path offered a trivial speedup for a
call that occurs once per turn — not worth the complexity.

**Threading contract change (intentional):** the CPython fast path previously
delivered the sentinel synchronously within the same event-loop tick when called
from the event-loop thread.  The new implementation always defers by at least one
tick via `run_coroutine_threadsafe`.  This is correct: `consume_output` processes
items asynchronously regardless, so same-tick delivery was never required for
correctness.

**`RuntimeError` scope:** in the old code, `RuntimeError` from `call_soon_threadsafe`
(loop closed) was caught at the queue call site.  `asyncio.Queue.put_nowait` raises
only `QueueFull`, not `RuntimeError`, so the old catch and the new outer
`except RuntimeError: pass` (wrapping `run_coroutine_threadsafe`) cover the same
failure mode — loop already closed — with identical swallow semantics.

### Behavior table

| Queue state at flush_output call | Outcome |
|----------------------------------|---------|
| Queue has room | Sentinel enqueued immediately |
| Queue full, drains within one tick | Sentinel enqueued on retry |
| Queue full after retry | Warning logged; turn flush skipped |
| Event loop torn down | `RuntimeError` swallowed silently |

### Tests (8)

- `test_flush_sentinel_enqueued_when_room` — queue empty; `flush_output()` → queue
  receives `None`
- `test_flush_sentinel_retry_on_full` — create `asyncio.Queue(maxsize=4)`; fill
  all 4 slots; schedule two coroutines concurrently via `asyncio.gather`:
  `_send_flush()` (under test) and `drain_one()` which does
  `await asyncio.sleep(0); await queue.get()`.  During `_send_flush()`'s
  `await asyncio.sleep(0)` yield, `drain_one()` removes one item; on retry,
  `put_nowait(None)` succeeds.  Drive via `loop.run_until_complete(gather(...))`.
  Assert the last item retrieved from the queue is `None` and no warning logged.
- `test_flush_sentinel_logs_warning_when_both_tries_fail` — queue stays full through
  retry; `logger.warning` called with "sentinel dropped after retry"
- `test_flush_sentinel_no_warning_on_success` — clean enqueue does not log
- `test_flush_uses_run_coroutine_threadsafe_regardless_of_fast_path` — patch
  `asyncio.run_coroutine_threadsafe` with a `MagicMock`; call `flush_output()` with
  `_CPYTHON_FAST_PATH=True`, assert mock called once; reset; repeat with
  `_CPYTHON_FAST_PATH=False`, assert mock called once.  Confirms the old branching
  on `_CPYTHON_FAST_PATH` is gone and the single path is always taken.
- `test_flush_runtime_error_swallowed` — `run_coroutine_threadsafe` raises
  `RuntimeError` (loop closed); no exception propagates
- `test_flush_noop_when_event_loop_none` — `app._event_loop = None`; returns
  without error
- `test_flush_sentinel_arrives_after_data_chunks` — `asyncio.Queue(maxsize=8)`
  with 7 data chunks already enqueued; call `flush_output()`; consumer drains all
  8 slots; assert the 8th (last) item retrieved is `None`

---

## M3 — No upstream backpressure signal (design note + soft metric)

### Problem

`write_output()` never signals to the CLI caller that the queue is pressured.  The
caller (`cli._emit_stream_text`) has no way to throttle.

### Design decision (won't add blocking backpressure)

Blocking the CLI worker thread to wait for queue drain would stall the API stream
reader and risk `httpx` / `anthropic-sdk` read timeouts (typically 60 s).  Hard
back-pressure in an SSE pipeline is generally wrong.

### Fix (soft metric only)

Add a `status_output_pressure: reactive[bool]` to `HermesApp` (alongside
`status_output_dropped`).  Set it in `write_output()` when queue depth crosses 75%
capacity; clear it when depth drops below 50%.  This lets widgets display a
"queue pressure" indicator without blocking the producer.

```python
# app.py — near status_output_dropped
status_output_pressure: reactive[bool] = reactive(False)

# io.py write_output() — inside the try block, after both CPython and
# call_soon_threadsafe branches succeed, and AFTER the existing
# status_output_dropped reset (lines 130-131).  Full placement:
#
#   try:
#       if _CPYTHON_FAST_PATH:
#           app._output_queue.put_nowait(text)
#       else:
#           app._event_loop.call_soon_threadsafe(...)
#       if app.status_output_dropped:          # existing reset
#           app.status_output_dropped = False
#       # ↓ M3 addition starts here
#       qsize = app._output_queue.qsize()
#       maxsize = app._output_queue.maxsize    # asyncio.Queue stdlib property
#       if not app.status_output_pressure and qsize >= maxsize * 3 // 4:
#           app.status_output_pressure = True
#       elif app.status_output_pressure and qsize < maxsize // 2:
#           app.status_output_pressure = False
#   except asyncio.QueueFull:
#       ...
qsize = app._output_queue.qsize()
maxsize = app._output_queue.maxsize
if not app.status_output_pressure and qsize >= maxsize * 3 // 4:
    app.status_output_pressure = True
elif app.status_output_pressure and qsize < maxsize // 2:
    app.status_output_pressure = False
```

No widget is required to act on this — it is a metric, not a control signal.

### Tests (6)

Most M3 tests use `asyncio.Queue(maxsize=8)` for concrete item counts.  With
`maxsize=8`: set threshold = `8*3//4 = 6`; clear threshold = `8//2 = 4`.
The "not set below threshold" test uses `maxsize=100` to hit an exact 74/75 item
boundary that `maxsize=8` cannot represent cleanly.

- `test_pressure_set_at_75pct` — `maxsize=8` (threshold = `8*3//4 = 6`); directly
  fill queue with 5 items; call `write_output()` → `qsize=6` (exactly 75%);
  `6 >= 6` → assert `status_output_pressure is True`
- `test_pressure_cleared_at_50pct` — `maxsize=8` (`maxsize//2 = 4`); set flag True;
  drain queue to 2 items; call `write_output()` → `qsize=3` (37.5%);
  `3 < 4` → assert `status_output_pressure is False`
- `test_pressure_not_set_below_threshold` — `maxsize=100`; directly fill queue with
  73 items; call `write_output()` → `qsize=74` (74%); `74 >= 75` is False;
  assert `status_output_pressure is False`
- `test_pressure_cleared_not_below_50` — `maxsize=8`; set flag True; drain queue to
  5 items; call `write_output()` → `qsize=6` (75%); `6 < 4` is False;
  assert `status_output_pressure is True` (flag unchanged)
- `test_pressure_independent_of_drop_flag` — `maxsize=8`; explicitly set
  `app.status_output_pressure = False`; fill queue to 8 via `queue.put_nowait`
  directly (bypassing `write_output` to avoid triggering the pressure path); call
  `write_output()` once → hits `QueueFull`, sets `status_output_dropped = True`;
  assert `status_output_pressure is False` (drop path does not touch pressure flag)
- `test_pressure_reactive_attribute_exists` — `hasattr(app, 'status_output_pressure')` True

---

## Implementation order

1. **L1** — add `logger.warning` in `write_output()`'s `except asyncio.QueueFull:`
   block; preserve existing `except RuntimeError: pass` block unchanged; no other
   logic change
2. **M2** — replace `flush_output()` body; remove both `_CPYTHON_FAST_PATH` and
   `call_soon_threadsafe` branches; use `run_coroutine_threadsafe` single path
3. **M3** — add `status_output_pressure` reactive to `app.py` near
   `status_output_dropped`; insert 4-line pressure update in `write_output()`
   inside the `try` block after the `status_output_dropped` reset

---

## Test file layout

```python
# tests/tui/test_streaming_io_hardening.py

class TestDropLogging:          # 4 tests  — L1
class TestFlushSentinelRetry:   # 8 tests  — M2
class TestPressureMetric:       # 6 tests  — M3
# Total: 18 tests
```

**L1 and M3 tests** use `types.SimpleNamespace` / `MagicMock` for app; no Textual
app or event loop required.

**M2 tests** require a real event loop.  Pattern:
```python
loop = asyncio.new_event_loop()
app._event_loop = loop
# ... set up queue ...
flush_output(app)           # schedules _send_flush() via run_coroutine_threadsafe
loop.run_until_complete(asyncio.gather(...))  # drain + assert
loop.close()
```
Tests that exercise `_send_flush()` directly (e.g. retry path) can import and
`await` it as a plain coroutine inside `loop.run_until_complete` without going
through `flush_output()`, using `asyncio.gather` to schedule a concurrent drain.
