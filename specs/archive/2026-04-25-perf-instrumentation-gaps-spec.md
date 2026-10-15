# Perf Instrumentation Gaps Spec

**Status:** IMPLEMENTED 2026-04-25; commit c3aa848e9; branch feat/perf-instrumentation-gaps

**Date:** 2026-04-25
**Branch base:** `main`
**Addresses:** PM-01 (tool call round-trip), PM-02 (queue depth metering), PM-03 (stream token jitter)
**Test file:** `tests/tui/test_perf_instrumentation_gaps.py`
**Estimated tests:** 31

---

## Overview

Three critical hot paths have zero latency measurement in production:

| Gap | Path | Impact |
|-----|------|--------|
| PM-01 | `start_tool_call()` → `complete_tool_call()` | Tool stalls invisible; no per-tool breakdown |
| PM-02 | `write_output()` queue depth | Drops happen silently; saturation has no pre-warning |
| PM-03 | `mark_response_stream_delta()` chunk intervals | Burst/stall patterns invisible; tok/s is a post-hoc average only |

All three additions follow the existing `perf.py` primitives (`PerfRegistry`, `SuspicionDetector`,
log tags `[PERF]`, `[LOOP]`, `[WORKERS]`, `[FPS]`) and extend them with three new tag families:
`[TOOL]`, `[QUEUE]`, `[STREAM]`.

---

## PM-01 — Tool Call Round-Trip Latency

### Problem

`start_tool_call()` in `services/tools.py` stores `start_s` (seconds since turn start, a
turn-relative float) on `_ToolCallRecord`. `complete_tool_call()` computes duration from
`block._stream_started_at` — which is the *streaming block creation time*, not the tool start
time. These differ by at least the DOM-mount latency. Neither value is recorded into
`PerfRegistry`, and there is no `[TOOL]` log tag anywhere.

Result: a 10-second tool call looks identical in logs to a 200ms one. Repeated slow tools (e.g.
a shell command blocked on a lock) produce no alarm.

### Fix

#### 1. `ToolCallViewState` — add `started_at: float`

**File:** `hermes_cli/tui/services/tools.py`

`ToolCallViewState` (dataclass around line 40) gains one field:

```python
started_at: float = field(default_factory=time.monotonic)
```

`started_at` is set at construction time. The adopted-path and direct-start-path both create a
`ToolCallViewState` inside `start_tool_call()`, so the timestamp is captured at tool-start
(not gen-block creation, which can be seconds earlier).

On the adopted path (~line 690) where `view.tool_call_id` is assigned, add:

```python
view.started_at = _time.monotonic()
```

This resets the stamp from the gen-block creation time to the actual tool start.

#### 2. `complete_tool_call()` — compute dur_ms from view.started_at

Replace the existing duration string computation (lines 892-898) with:

```python
dur_ms: float = 0.0
if view is not None:
    dur_ms = (_time.monotonic() - view.started_at) * 1000.0
    if dur_ms >= 1000:
        duration = f"{dur_ms/1000:.1f}s"
    else:
        duration = f"{dur_ms:.0f}ms"
elif block is not None:
    started = getattr(block, "_stream_started_at", None)
    if started is not None:
        elapsed_ms = (_time.monotonic() - started) * 1000.0
        if elapsed_ms >= 1000:
            duration = f"{elapsed_ms/1000:.1f}s"
        else:
            duration = f"{elapsed_ms:.0f}ms"
```

The `hasattr` guard is redundant since `started_at` is a typed dataclass field always present.
Use `view is not None` as the sole guard. The `elif block is not None` branch preserves the
existing `_stream_started_at` fallback for the unknown-id completion path where `view is None`.

Also remove the now-dead inline `import time as _t` at the top of `complete_tool_call()` (line 888)
— the replacement uses the module-level `_time` import instead.

#### 3. `perf.py` — add `ToolCallProbe`

New class in `hermes_cli/tui/perf.py`:

```python
class ToolCallProbe:
    """Per-tool-name latency recorder and alarm escalator.

    Records into the module-level _registry under "tool:<tool_name>" and emits
    [TOOL] log lines. Slow completions emit [PERF-ALARM] via SuspicionDetector.
    """

    _BUDGET_MS = 5_000.0   # 5 s — user-perceptible stall
    _SEVERE_MS = 30_000.0  # 30 s — runaway tool

    def __init__(self) -> None:
        self._detectors: dict[str, SuspicionDetector] = {}

    def _detector(self, tool_name: str) -> SuspicionDetector:
        if tool_name not in self._detectors:
            self._detectors[tool_name] = SuspicionDetector(
                f"tool:{tool_name}",
                budget_ms=self._BUDGET_MS,
                severe_ms=self._SEVERE_MS,
                burst_window=4,
                burst_count=2,
                streak_count=2,
                cooldown_s=30.0,
            )
        return self._detectors[tool_name]

    def record(
        self,
        tool_name: str,
        tool_call_id: str,
        dur_ms: float,
        *,
        is_error: bool = False,
    ) -> None:
        """Record one tool completion; emit log line; escalate if slow."""
        label = f"tool:{tool_name}"
        _registry.record(label, dur_ms)

        status = "err" if is_error else "ok"
        msg = (
            f"[TOOL] {tool_name} id={tool_call_id[:8]} "
            f"dur={dur_ms:.0f}ms status={status}"
        )
        if dur_ms > self._BUDGET_MS:
            log.warning(f"{msg} ⚠ OVER {self._BUDGET_MS/1000:.0f}s budget")
        else:
            log(msg)

        self._detector(tool_name).observe(
            dur_ms,
            detail=f"id={tool_call_id[:8]} status={status}",
        )

    def stats(self, tool_name: str) -> "dict[str, float]":
        return _registry.stats(f"tool:{tool_name}")


_tool_probe = ToolCallProbe()
```

#### 4. Wire probe in `complete_tool_call()`

After computing `dur_ms`, call:

```python
from hermes_cli.tui.perf import _tool_probe
_tool_probe.record(tool_name, tool_call_id, dur_ms, is_error=is_error)
```

#### Logging contract

| Tag | Level | When |
|-----|-------|------|
| `[TOOL] <name> id=<8chars> dur=<ms>ms status=ok\|err` | INFO | Every completion |
| `[TOOL] <name> ... ⚠ OVER 5000ms budget` | WARNING | dur > 5 s |
| `[PERF-ALARM] tool:<name>: severe spike: <ms>ms >= 30000ms` | ERROR | SuspicionDetector fires (severe) |
| `[PERF-ALARM] tool:<name>: N consecutive samples over 5000ms` | WARNING | SuspicionDetector fires (streak) |

Note: `SuspicionDetector.observe()` always emits the `[PERF-ALARM]` prefix (hardcoded in `perf.py`).
The label `tool:<name>` distinguishes tool alarms from other `[PERF-ALARM]` sources.

#### Budget table addition (perf.py docstring)

Add to the `Expected metrics` table:

```
| tool call round-trip (p95)           | 5 000 ms | 5 000 ms  |
```

### Tests (10)

All in `tests/tui/test_perf_instrumentation_gaps.py`, class `TestToolCallProbe`:

1. `test_record_fast_call_logs_info` — `dur_ms=200`, assert `[TOOL]` in log output, no warning
2. `test_record_slow_call_logs_warning` — `dur_ms=6000`, assert `⚠ OVER 5000ms` in log
3. `test_record_error_call_logs_status_err` — `is_error=True`, assert `status=err` in log
4. `test_registry_populated_after_record` — record 3 calls, assert `_registry.p50("tool:bash")` > 0
5. `test_stats_returns_correct_p50` — 5 known values → median matches
6. `test_suspicion_detector_fires_on_streak` — record 3 consecutive 6000ms calls, assert `[PERF-ALARM]` in log
7. `test_suspicion_detector_cooldown_suppresses` — fire once, immediately fire again, assert second alarm suppressed
8. `test_suspicion_detector_severe_bypasses_cooldown` — 35000ms spike during cooldown, assert alarm still fires
9. `test_started_at_set_at_tool_start_not_gen_block` — verify adopted-path resets `started_at` vs gen-block creation time
10. `test_complete_tool_call_uses_view_started_at` — mock `view.started_at` to known monotonic, verify `dur_ms` within 5ms

---

## PM-02 — Output Queue Depth Metering

### Problem

`services/io.py` `write_output()` catches `asyncio.QueueFull` and logs a plain
`logger.warning("Output queue full — dropped chunk (backpressure)")`. There is no:
- drop counter (can't tell if there were 1 or 1000 drops)
- pre-drop threshold warning (no signal before saturation)
- periodic queue depth sample (depth never reported unless a drop happens)
- `PerfRegistry` recording (no p50/p95 of depth over time)

Queue maxsize is 4096 (`app.py:438`). At 80% = 3277 items the queue is approaching saturation
but callers get no warning.

### Fix

#### 1. `perf.py` — add `QueueDepthProbe`

`SuspicionDetector` expects latency values in milliseconds — using it for a ratio (0.0–1.0)
with `budget_ms=0.0` would fire an alarm on every single observation, and `observe(1.0)` with
`severe_ms=1.0` would emit ERROR-level alarms on every drop. Use a simple manual drop
counter + streak tracker instead; emit `[QUEUE-ALARM]` directly.

```python
class QueueDepthProbe:
    """Samples asyncio.Queue depth; warns on saturation; counts drops.

    Call tick(queue) from a 1 Hz timer. Call record_drop() from QueueFull
    handlers instead of logging directly.
    """

    _SATURATION_RATIO = 0.80    # warn at 80% of maxsize
    _HEARTBEAT_INTERVAL = 30    # ticks between unconditional [QUEUE] logs (~30 s at 1 Hz)
    _DROP_ALARM_COUNT = 3       # cumulative drops that trigger a [QUEUE-ALARM]

    def __init__(self) -> None:
        self._drop_count: int = 0
        self._ticks: int = 0

    def record_drop(self) -> None:
        """Call on every QueueFull; replaces bare logger.warning."""
        self._drop_count += 1
        log.warning(
            f"[QUEUE-DROP] output queue full "
            f"total_drops={self._drop_count}"
        )
        _registry.record("queue_drops", 1.0)
        if self._drop_count == self._DROP_ALARM_COUNT:
            log.warning(
                f"[QUEUE-ALARM] queue-depth: {self._drop_count} drops accumulated"
            )

    def tick(self, queue: "asyncio.Queue[Any]") -> int:
        """Sample depth; emit logs; return current depth."""
        self._ticks += 1
        depth = queue.qsize()
        maxsize = queue.maxsize or 1
        ratio = depth / maxsize

        _registry.record("queue_depth", float(depth))

        saturated = ratio >= self._SATURATION_RATIO
        if saturated:
            log.warning(
                f"[QUEUE-WARN] depth={depth}/{maxsize} "
                f"({ratio*100:.0f}%) approaching saturation "
                f"drops={self._drop_count}"
            )
        elif self._ticks % self._HEARTBEAT_INTERVAL == 0:
            log(
                f"[QUEUE] depth={depth}/{maxsize} "
                f"drops={self._drop_count}"
            )

        return depth

    @property
    def drop_count(self) -> int:
        return self._drop_count

    def stats(self) -> "dict[str, float]":
        return _registry.stats("queue_depth")


_queue_probe = QueueDepthProbe()
```

#### 2. `services/io.py` — replace bare logger.warning with probe.record_drop()

**Current** (line 132-134):
```python
except asyncio.QueueFull:
    logger.warning("Output queue full — dropped chunk (backpressure)")
    app.status_output_dropped = True
```

**Replace with:**
```python
except asyncio.QueueFull:
    from hermes_cli.tui.perf import _queue_probe
    _queue_probe.record_drop()
    app.status_output_dropped = True
```

`_queue_probe.record_drop()` logs `[QUEUE-DROP]` at WARNING (same human-visible level as
before) and additionally feeds PerfRegistry and fires `[QUEUE-ALARM]` at the drop threshold.

#### 3. `services/spinner.py` — tick probe from `SpinnerService.tick_duration`

The 1 Hz tick is `SpinnerService.tick_duration()` in `hermes_cli/tui/services/spinner.py`
(not `app.py`). The app wires it via `self.set_interval(1.0, self._svc_spinner.tick_duration)`.

In `SpinnerService.tick_duration()`, after the `app._worker_watcher.tick()` call, add:

```python
from hermes_cli.tui.perf import _queue_probe
_queue_probe.tick(app._output_queue)
```

#### Logging contract

| Tag | Level | When |
|-----|-------|------|
| `[QUEUE] depth=<n>/<max> drops=<total>` | INFO | Every 30 ticks (~30 s at 1 Hz) |
| `[QUEUE-WARN] depth=<n>/<max> (<pct>%) approaching saturation drops=<n>` | WARNING | depth ≥ 80% of maxsize |
| `[QUEUE-DROP] output queue full total_drops=<n>` | WARNING | Each QueueFull |
| `[QUEUE-ALARM] queue-depth: <N> drops accumulated` | WARNING | Cumulative drops reach `_DROP_ALARM_COUNT` (3) |

#### Budget table addition

```
| output queue depth (healthy)         | < 80%    | > 80%     |
```

### Tests (11)

Class `TestQueueDepthProbe`:

1. `test_record_drop_increments_counter` — call record_drop() 3×, assert drop_count == 3
2. `test_record_drop_logs_queue_drop_tag` — assert `[QUEUE-DROP]` in log, total_drops present
3. `test_record_drop_populates_registry` — record_drop() → `_registry.stats("queue_drops")["count"] == 1`
4. `test_tick_healthy_no_warning` — queue at 10% capacity, tick() → no `[QUEUE-WARN]` in log
5. `test_tick_saturated_logs_warn` — queue at 90% capacity, tick() → `[QUEUE-WARN]` in log
6. `test_tick_returns_depth` — queue qsize=100, tick() → returns 100
7. `test_tick_records_into_registry` — tick() 5× → `_registry.stats("queue_depth")["count"] == 5`
8. `test_heartbeat_logs_every_30_ticks` — tick() 30× at healthy depth → exactly one `[QUEUE]` heartbeat
9. `test_heartbeat_suppressed_when_saturated` — tick() at >80% every time, no `[QUEUE]` heartbeat (warn instead)
10. `test_alarm_fires_on_repeated_drops` — record_drop() 3× → `[QUEUE-ALARM]` emitted
11. `test_io_service_calls_probe_on_queue_full` — mock `asyncio.QueueFull` in `write_output`, assert `_queue_probe.record_drop` called once

---

## PM-03 — Streaming Token Rate Jitter

### Problem

`mark_response_stream_delta()` (`app.py` ~line 1781) appends `(monotonic, est_tokens)` to a
2-second sliding window. `live_tok_s` is computed as `sum(tokens) / span` — a rolling average,
not a per-chunk measurement. There is no record of *when* each chunk arrived relative to the
previous chunk, so:

- A 3-second gap between chunks (a real stall) looks identical to normal 50ms chunk spacing
- A burst of 200 tokens in 10ms (provider batching artefact) is invisible
- No `PerfRegistry` entry → no p50/p95 of inter-chunk gap available

### Fix

#### 1. `app.py` — track inter-chunk gap in `mark_response_stream_delta`

Add instance variable `_last_stream_chunk_ts: float | None = None` (initialised to `None` in
`mark_response_stream_started()`; cleared in `finalize_response_metrics()`).

In `mark_response_stream_delta()`, after the existing `est_tokens` computation:

```python
now = _time.monotonic()
if self._last_stream_chunk_ts is not None:
    gap_ms = (now - self._last_stream_chunk_ts) * 1000.0
    from hermes_cli.tui.perf import _stream_probe
    _stream_probe.record_chunk(gap_ms, est_tokens)
self._last_stream_chunk_ts = now
```

#### 2. `perf.py` — add `StreamJitterProbe`

```python
class StreamJitterProbe:
    """Tracks inter-chunk gap for assistant streaming tokens.

    Detects stalls (gap > 2 s) and bursts (gap < 5 ms) in the token stream.
    Records "stream_chunk_gap_ms" into PerfRegistry.
    Emits session summary at turn end via summarize().
    """

    _STALL_MS = 2_000.0    # gap > 2 s → stall
    _BURST_MS = 5.0        # gap < 5 ms → burst (provider batching)

    def __init__(self) -> None:
        self._stall_count: int = 0
        self._chunk_count: int = 0
        self._alarm = SuspicionDetector(
            "stream-stall",
            budget_ms=self._STALL_MS,
            severe_ms=10_000.0,
            burst_window=3,
            burst_count=2,
            streak_count=2,
            cooldown_s=10.0,
        )

    def record_chunk(self, gap_ms: float, tokens: int) -> None:
        """Record one inter-chunk gap; emit logs if stall or burst."""
        self._chunk_count += 1
        _registry.record("stream_chunk_gap_ms", gap_ms)

        if gap_ms >= self._STALL_MS:
            self._stall_count += 1
            log.warning(
                f"[STREAM-STALL] gap={gap_ms:.0f}ms tokens={tokens} "
                f"stalls={self._stall_count}"
            )
            self._alarm.observe(gap_ms, detail=f"tokens={tokens}")
        elif gap_ms < self._BURST_MS and tokens > 0:
            log(
                f"[STREAM-BURST] gap={gap_ms:.1f}ms tokens={tokens} "
                f"rapid batch"
            )
        else:
            log(
                f"[STREAM] chunk_gap={gap_ms:.1f}ms tokens={tokens}"
            )

    def summarize(self) -> None:
        """Log turn-end summary; call from finalize_response_metrics()."""
        if self._chunk_count == 0:
            return
        stats = _registry.stats("stream_chunk_gap_ms")
        log(
            f"[STREAM-SUMMARY] chunks={self._chunk_count} "
            f"p50={stats['p50']:.0f}ms p95={stats['p95']:.0f}ms "
            f"max={stats['max']:.0f}ms stalls={self._stall_count}"
        )
        # Reset for next turn
        self._chunk_count = 0
        self._stall_count = 0
        _registry.clear("stream_chunk_gap_ms")

    @property
    def stall_count(self) -> int:
        return self._stall_count

    @property
    def chunk_count(self) -> int:
        return self._chunk_count

    def stats(self) -> "dict[str, float]":
        return _registry.stats("stream_chunk_gap_ms")


_stream_probe = StreamJitterProbe()
```

#### 3. `app.py` — call `_stream_probe.summarize()` at turn end

In `finalize_response_metrics()`, before clearing `_response_token_window`:

```python
from hermes_cli.tui.perf import _stream_probe
_stream_probe.summarize()
self._last_stream_chunk_ts = None
```

#### 4. `app.py` — reset `_last_stream_chunk_ts` on stream start

In `mark_response_stream_started()`:

```python
self._last_stream_chunk_ts = None
```

#### Logging contract

| Tag | Level | When |
|-----|-------|------|
| `[STREAM] chunk_gap=<ms>ms tokens=<n>` | INFO | Normal chunk (2s > gap >= 5ms) |
| `[STREAM-STALL] gap=<ms>ms tokens=<n> stalls=<n>` | WARNING | gap >= 2000ms |
| `[STREAM-BURST] gap=<ms>ms tokens=<n> rapid batch` | INFO | gap < 5ms |
| `[PERF-ALARM] stream-stall: ...` | WARNING/ERROR | SuspicionDetector fires |
| `[STREAM-SUMMARY] chunks=<n> p50=<ms>ms p95=<ms>ms max=<ms>ms stalls=<n>` | INFO | Each turn end |

#### Budget table addition

```
| stream inter-chunk gap (healthy)     | < 2 000 ms | > 2 000 ms |
```

### Tests (10)

Class `TestStreamJitterProbe`:

1. `test_normal_chunk_logs_stream_tag` — gap=100ms, assert `[STREAM]` in log
2. `test_stall_logs_stream_stall_tag` — gap=2500ms, assert `[STREAM-STALL]` in log, stall_count == 1
3. `test_burst_logs_stream_burst_tag` — gap=2ms tokens=10, assert `[STREAM-BURST]` in log
4. `test_stall_increments_stall_count` — 3 stall calls, assert stall_count == 3
5. `test_record_chunk_populates_registry` — 5 chunks → `stats()["count"] == 5`
6. `test_summarize_logs_stream_summary` — record 3 chunks, summarize() → `[STREAM-SUMMARY]` in log
7. `test_summarize_resets_counters` — record 3 chunks, summarize(), assert chunk_count == 0 stall_count == 0
8. `test_summarize_clears_registry` — record 5 chunks, summarize(), `stats()["count"] == 0`
9. `test_alarm_fires_on_repeated_stalls` — record 3 stall gaps, assert `[PERF-ALARM]` in log
10. `test_last_chunk_ts_reset_on_stream_start` — call mark_response_stream_started(), assert `_last_stream_chunk_ts is None`

---

## Cross-cutting: expected metrics table update

The `perf.py` module docstring `Expected metrics` table gains three rows:

```
| tool call round-trip (p95)           | 5 000 ms | 5 000 ms  |
| output queue depth                   | < 80%    | ≥ 80%     |
| stream inter-chunk gap               | < 2 000ms| ≥ 2 000ms |
```

---

## Files changed

| File | Change |
|------|--------|
| `hermes_cli/tui/perf.py` | Add `ToolCallProbe`, `QueueDepthProbe`, `StreamJitterProbe`; module-level singletons `_tool_probe`, `_queue_probe`, `_stream_probe`; update docstring metrics table |
| `hermes_cli/tui/services/tools.py` | `ToolCallViewState` gains `started_at`; adopted-path resets it; `complete_tool_call()` computes `dur_ms` from `view.started_at`; calls `_tool_probe.record()` |
| `hermes_cli/tui/services/io.py` | Replace bare `logger.warning` on `QueueFull` with `_queue_probe.record_drop()` |
| `hermes_cli/tui/services/spinner.py` | Add `_queue_probe.tick(app._output_queue)` in `SpinnerService.tick_duration()` after `_worker_watcher.tick()` |
| `hermes_cli/tui/app.py` | Add `_last_stream_chunk_ts`; remove dead inline `import time as _t` in `complete_tool_call()`; call `_stream_probe.record_chunk()` in `mark_response_stream_delta()`; call `_stream_probe.summarize()` + reset `_last_stream_chunk_ts` in `finalize_response_metrics()`; reset `_last_stream_chunk_ts` in `mark_response_stream_started()` |
| `tests/tui/test_perf_instrumentation_gaps.py` | New: 31 tests across 3 classes |

---

## Non-goals

- Exporting metrics to external systems (Prometheus, OpenTelemetry) — out of scope
- Widget mount cost measurement — separate spec if warranted
- DOM invalidation frequency tracking — separate spec if warranted
- Changing the `tok_s` display calculation — PM-03 adds jitter measurement; the existing rolling-average display is unchanged
