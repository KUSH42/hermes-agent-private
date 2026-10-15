# SPEC: TUI Streaming + Search Perf Benchmarks

**Status:** Reviewed  
**Branch:** feat/textual-migration  
**File:** `tests/tui/test_streaming_perf.py`

---

## Motivation

The existing `test_autocomplete_perf.py` covers the autocomplete hot path.
Four high-risk paths remain un-benchmarked:

| Path | Risk |
|---|---|
| `live_line.feed()` per-chunk (streaming) | Stutter if line-commit path is too slow |
| `HistorySearchOverlay._render_results()` | Event-loop block on Ctrl+F typing |
| Timer delivery under saturated output queue | Timer starvation → jitter spike |
| `OutputPanel.watch_scroll_y` call frequency | Over-invocation during scroll_end |

---

## §1 — `live_line.feed()` per-chunk throughput

### Architecture

The non-typewriter fast path (default mode) in `_consume_output`:

```
_output_queue.get()
  → live_line.feed(chunk)          # getattr(self, "_tw_enabled", False) — False by default
      → append(chunk)              # self._buf += chunk  (reactive descriptor → marks dirty)
          → if "\n" in _buf:       # line-commit path
              _commit_lines()      # Text.from_ansi() × lines + rl.write_with_source() × lines
  → call_after_refresh(scroll_end) # deferred
  → await asyncio.sleep(0)         # yield
```

**Architecture notes:**
- `self._buf` is `reactive("", repaint=True)`. `self._buf += chunk` triggers the reactive
  descriptor's `__set__`, marking the widget dirty. No explicit `self.refresh()` call.
- ANSI parsing (`Text.from_ansi()`) runs in `render()` (live cursor) and `_commit_lines()`
  (committed lines). NOT inside `feed()` or `append()`.
- Two cost tiers: mid-line chunks (no `\n`) — only reactive set; line-completing chunks
  (has `\n`) — `Text.from_ansi()` + `rl.write_with_source()` per committed line.
- `_tw_enabled` is set in `on_mount()`. `getattr(..., False)` guard in `feed()` means
  calling before mount silently takes non-typewriter path — mount is required for valid results.
- `_CPYTHON_FAST_PATH` in `app.py` is hardcoded `False`. `write_output()` always uses
  `call_soon_threadsafe`. Tests use `_output_queue.put_nowait()` directly (called from the
  event loop inside `run_test`) for deterministic ordering.
- Running many reactive `__set__` calls without yielding accumulates unapplied notifications.
  Insert `await pilot.pause()` every 50 calls to flush Textual's internal message queue and
  keep benchmarks representative of real streaming cadence.

### Test: `test_live_line_feed_midline_chunk_under_0_5ms`

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_live_line_feed_midline_chunk_under_0_5ms():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        live_line = app.query_one(LiveLineWidget)
        assert not getattr(live_line, "_tw_enabled", False)

        batch_times: list[float] = []
        for batch in range(4):       # 4 batches × 50 = 200 calls
            t0 = time.perf_counter()
            for _ in range(50):
                live_line.feed("a" * 40)
            batch_times.append((time.perf_counter() - t0) * 1000)
            await pilot.pause()      # flush reactive notifications between batches

        per_call_ms = [t / 50 for t in batch_times]
        median_ms = statistics.median(per_call_ms)
        _assert_or_warn(median_ms < 0.5, f"feed() mid-line median: {median_ms:.3f}ms (target <0.5ms)")
        _assert_or_warn(max(per_call_ms) < 1.0, f"feed() mid-line p99 approx: {max(per_call_ms):.3f}ms (target <1ms)")
```

### Test: `test_live_line_feed_line_commit_chunk_under_2ms`

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_live_line_feed_line_commit_chunk_under_2ms():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        live_line = app.query_one(LiveLineWidget)

        chunk = "hello " * 6 + "\n"
        batch_times: list[float] = []
        for batch in range(4):       # 4 batches × 25 = 100 calls
            t0 = time.perf_counter()
            for _ in range(25):
                live_line.feed(chunk)
            batch_times.append((time.perf_counter() - t0) * 1000)
            await pilot.pause()

        per_call_ms = [t / 25 for t in batch_times]
        median_ms = statistics.median(per_call_ms)
        _assert_or_warn(median_ms < 2.0, f"feed() line-commit median: {median_ms:.3f}ms (target <2ms)")
```

### Test: `test_consume_output_100_chunks_drains_within_5s`

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_consume_output_100_chunks_drains_within_5s():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        t_start = time.perf_counter()
        for i in range(100):
            app._output_queue.put_nowait(f"chunk {i}")
        app._output_queue.put_nowait(None)  # sentinel

        deadline = time.perf_counter() + 5.0
        while not app._output_queue.empty():
            if time.perf_counter() > deadline:
                pytest.fail("Queue did not drain within 5s")
            await pilot.pause()

        elapsed_ms = (time.perf_counter() - t_start) * 1000
        _assert_or_warn(elapsed_ms < 500, f"100-chunk drain: {elapsed_ms:.1f}ms (target <500ms)")
```

---

## §2 — `HistorySearchOverlay._render_results()` filter pass

### Architecture

On every Ctrl+F keystroke, `_render_results(query)` runs **on the event loop**:

1. `fuzzy_rank(query, candidates, limit=200)` — CPU-bound, no IO.
2. `for child in list(result_list.children): child.remove()` — DOM teardown.
3. `if items: result_list.mount(*items)` — skipped on empty results.
4. `call_after_refresh(self._update_selection)` — deferred CSS class updates.

`TurnCandidate.display` = `e.plain_text` (full response text, ~500–2000 chars).
Use realistically-sized strings. `fuzzy_rank` only reads `.display` and calls
`dataclasses.replace()`. `TurnCandidate` does not inherit `Candidate` (re-implements
fields inline to avoid slots-inheritance restriction) but is duck-type compatible at runtime.

`_TurnEntry` requires: `panel: MessagePanel, index: int, plain_text: str, display: str`.
For render-path tests, only `entry.display` and `entry.index` are read by `TurnResultItem`.
`entry.panel` is accessed only in `action_jump_to` (not triggered by `_render_results`).
Use `MagicMock()` for the `panel` field.

Query selection: use `"wo"` or `"rd"` against `"word " * N` — valid subsequences.
Do NOT use `"abc"` against `"word "` content (no matching characters → zero results →
`mount()` skipped → measures only DOM teardown, not the full render path).

### Test: `test_history_fuzzy_rank_50_candidates_under_2ms`

```python
@pytest.mark.slow
def test_history_fuzzy_rank_50_candidates_under_2ms():
    body = "\n".join(["word " * 20] * 10)
    candidates = [
        TurnCandidate(
            display=body,
            entry=_TurnEntry(panel=MagicMock(), index=i, plain_text=body, display="word word"),
        )
        for i in range(50)
    ]
    times = []
    for _ in range(50):
        t0 = time.perf_counter()
        fuzzy_rank("wo", candidates, limit=200)
        times.append((time.perf_counter() - t0) * 1000)
    median_ms = statistics.median(times)
    _assert_or_warn(median_ms < 2.0, f"fuzzy_rank 50 TurnCandidates median: {median_ms:.3f}ms (target <2ms)")
```

### Test: `test_history_render_results_50_turns_under_16ms`

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_history_render_results_50_turns_under_16ms():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        overlay = app.query_one(HistorySearchOverlay)
        body = "\n".join(["word " * 20] * 10)
        overlay._candidates = [
            TurnCandidate(
                display=body,
                entry=_TurnEntry(panel=MagicMock(), index=i, plain_text=body, display="word word"),
            )
            for i in range(50)
        ]
        overlay.add_class("--visible")   # cosmetic only — does not call _render_results()
        await pilot.pause()

        t0 = time.perf_counter()
        overlay._render_results("wo")    # "wo" matches all 50 candidates
        await pilot.pause()              # flush DOM ops
        elapsed_ms = (time.perf_counter() - t0) * 1000

        _assert_or_warn(elapsed_ms < 16.0, f"_render_results single call: {elapsed_ms:.1f}ms (target <16ms)")
```

### Test: `test_history_render_results_keystroke_loop_under_16ms_median`

Measures **per-iteration cost** (= `_render_results()` call + Textual DOM flush via `pilot.pause()`).
This is the meaningful wall-clock budget: the UI is blocked for the full iteration window.

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_history_render_results_keystroke_loop_under_16ms_median():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        overlay = app.query_one(HistorySearchOverlay)
        body = "\n".join(["word " * 20] * 10)
        overlay._candidates = [
            TurnCandidate(
                display=body,
                entry=_TurnEntry(panel=MagicMock(), index=i, plain_text=body, display="word word"),
            )
            for i in range(50)
        ]
        overlay.add_class("--visible")
        await pilot.pause()

        queries = ["w", "wo", "wor", "word", "rd", "d", "o", "wd",
                   "wrd", "w", "wo", "wor", "word", "rd", "d", "o",
                   "wd", "wrd", "w", "wo"]
        times = []
        for q in queries:
            t0 = time.perf_counter()
            overlay._render_results(q)
            await pilot.pause()
            times.append((time.perf_counter() - t0) * 1000)

        median_ms = statistics.median(times)
        max_ms = max(times)
        _assert_or_warn(median_ms < 16.0, f"keystroke loop median: {median_ms:.1f}ms (target <16ms)")
        _assert_or_warn(max_ms < 50.0, f"keystroke loop max per-iteration: {max_ms:.1f}ms (target <50ms)")
```

---

## §3 — Timer delivery under saturated output queue

### Architecture

`_consume_output` is `@work(exclusive=True)`. After `on_mount` starts the worker,
it blocks on `await self._output_queue.get()`. Each consumed chunk runs:
`live_line.feed()` → `call_after_refresh(scroll_end)` → `await asyncio.sleep(0)`.

`sleep(0)` overhead: ~1–5µs/cycle. 500 chunks × 5µs ≈ 2.5ms total.
A `set_timer(0.1, cb)` one-shot fires after the first `sleep(0)` that lands ≥ 100ms
past schedule. Expected delivery: ~103ms. Budget: 200ms.

Worker start timing: `@work` dispatches asynchronously. Chunks enqueued before the worker's
first `get()` pile up and drain in rapid succession — the timer scenario still holds.

### Test: `test_timer_fires_under_load_no_starvation`

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_timer_fires_under_load_no_starvation():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        fired_at: list[float] = []
        t0 = time.perf_counter()

        def on_timer() -> None:
            fired_at.append(time.perf_counter() - t0)

        app.set_timer(0.1, on_timer)
        for i in range(500):
            app._output_queue.put_nowait(f"chunk {i}")

        deadline = time.perf_counter() + 2.0
        while not fired_at:
            if time.perf_counter() > deadline:
                pytest.fail("Timer did not fire within 2s")
            await pilot.pause()

        _assert_or_warn(fired_at[0] < 0.2, f"Timer fired at {fired_at[0]*1000:.0f}ms (target <200ms)")
```

### Test: `test_event_loop_probe_jitter_under_load`

`EventLoopLatencyProbe(budget_ms=20.0, expected_interval_s=0.05)`:
- `_expected_ms = 50ms`, `budget_ms = 20ms`
- Any actual interval > 70ms → jitter = actual − 50 > 20 → `over_budget_count` increments
- A 50ms event-loop stall → actual ≈ 100ms → jitter = 50ms > 20ms → detected

`probe.tick` is a plain `def` — valid `set_interval` callback.

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_event_loop_probe_jitter_under_load():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        probe = EventLoopLatencyProbe(budget_ms=20.0, expected_interval_s=0.05)
        app.set_interval(0.05, probe.tick)   # 50ms recurring timer

        for i in range(200):
            app._output_queue.put_nowait(f"chunk {i}")

        # asyncio.sleep() yields test coroutine; Textual event loop continues running.
        # ~30 probe ticks (1.5s / 0.05s) fire while 200 chunks drain.
        await asyncio.sleep(1.5)
        await pilot.pause()

        assert probe.over_budget_count == 0, (
            f"Event loop stalled under streaming load: {probe.over_budget_count} jitter spikes > 50ms"
        )
```

---

## §4 — `OutputPanel.watch_scroll_y` call frequency

### Architecture

`watch_scroll_y(new_y)` is Textual's auto-discovered reactive watcher on `scroll_y`
(inherited from `ScrollableContainer`). Fires once per value change.
During streaming, `call_after_refresh(panel.scroll_end, animate=False)` runs per chunk
when `not panel._user_scrolled_up`. Each `scroll_end()` sets `scroll_y = max_scroll_y`,
triggering `watch_scroll_y` once. `max_scroll_y` is a **read-only** Textual property.

Per 100 chunks: at most **100 invocations**. Deduplication may reduce this further
(multiple `call_after_refresh(scroll_end)` in the same frame → single `scroll_end` call).

### Test: `test_scroll_handler_invocation_count_per_100_chunks`

**Patching note:** `panel.watch_scroll_y = counting_watcher` replaces only `OutputPanel`'s
watcher at the instance level. The base class `Widget.watch_scroll_y` (scrollbar refresh)
is also named `watch_scroll_y` in the MRO — Textual's reactive machinery calls the name
returned by `getattr`, which is the instance override. The base-class scroll rendering is
intentionally suppressed by this override; visual scrolling may degrade in the test app.
The `original(panel, new_y)` forward call restores `OutputPanel`'s own logic but does NOT
chain to `Widget.watch_scroll_y`. This is acceptable for a pure invocation-count benchmark.

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_scroll_handler_invocation_count_per_100_chunks():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        panel = app.query_one(OutputPanel)
        # Use a plain closure — NOT an instance method — so invoke_watcher's
        # count_parameters() sees exactly 1 param and calls fn(new_value).
        # A method-style def (self, new_y) would cause invoke_watcher to call
        # fn(old_value, new_value) with self=old_value — silently wrong.
        count_box = [0]
        original_fn = OutputPanel.watch_scroll_y  # unbound function

        def counting_watcher(new_y: float) -> None:
            count_box[0] += 1
            original_fn(panel, new_y)

        panel.watch_scroll_y = counting_watcher   # instance-level override

        for i in range(100):
            app._output_queue.put_nowait(f"chunk {i}")
        app._output_queue.put_nowait(None)

        deadline = time.perf_counter() + 5.0
        while not app._output_queue.empty():
            if time.perf_counter() > deadline:
                pytest.fail("Queue did not drain within 5s")
            await pilot.pause()
        await pilot.pause()   # flush deferred scroll calls

        _assert_or_warn(count_box[0] <= 100, f"watch_scroll_y called {count_box[0]} times per 100 chunks (target ≤100)")
```

### Test: `test_scroll_handler_cost_under_0_1ms`

Direct method-body benchmark. Measures code inside `watch_scroll_y` only (one `float`
comparison + one `bool` write). Does NOT measure reactive dispatch overhead — that path
is exercised by `test_scroll_handler_invocation_count_per_100_chunks`.

```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_scroll_handler_cost_under_0_1ms():
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        panel = app.query_one(OutputPanel)
        times = []
        for _ in range(1000):
            t0 = time.perf_counter()
            panel.watch_scroll_y(9999.0)   # max_scroll_y ≈ 0 in test → True branch
            times.append((time.perf_counter() - t0) * 1000)

        median_ms = statistics.median(times)
        _assert_or_warn(median_ms < 0.1, f"watch_scroll_y method body: {median_ms:.4f}ms (target <0.1ms)")
```

---

## §5 — Shared infrastructure

### Imports

```python
from __future__ import annotations

import asyncio
import os
import statistics
import time
import warnings
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.fuzzy import fuzzy_rank
from hermes_cli.tui.perf import EventLoopLatencyProbe
from hermes_cli.tui.widgets import (
    HistorySearchOverlay,
    LiveLineWidget,
    OutputPanel,
    TurnCandidate,
    _TurnEntry,
)
```

`_TurnEntry` is not exported from `__init__.py` but is importable from
`hermes_cli.tui.widgets` directly (Python does not enforce private names in modules).
The leading underscore is a convention; existing tests (`test_history_search.py`) already
import it from `widgets` directly.

### `_STRICT` + `_assert_or_warn`

```python
_STRICT = os.environ.get("PERF_STRICT") == "1"

def _assert_or_warn(condition: bool, message: str) -> None:
    if _STRICT:
        assert condition, message
    elif not condition:
        warnings.warn(f"PERF: {message}", stacklevel=2)
```

### Test runner command

```bash
pytest -m slow tests/tui/test_streaming_perf.py -o "addopts="
```

`-o "addopts="` clears `addopts = "-m 'not integration' -n auto"` — removes both xdist
(required: Textual tests are not xdist-safe) and the integration-test marker filter.
Scoping to a single file path prevents accidental integration-test collection.
Same pattern as `test_autocomplete_perf.py`.

### Timeout safety

All queue-drain tests use finite-deadline polling, not raw `asyncio.sleep`:
```python
deadline = time.perf_counter() + 5.0
while not app._output_queue.empty():
    if time.perf_counter() > deadline:
        pytest.fail("Queue did not drain within 5s")
    await pilot.pause()
```

---

## §6 — Budget table

| Path | Budget | PERF_STRICT threshold | Over-budget lever |
|---|---|---|---|
| `feed()` mid-line chunk | 0.5ms median | Yes | Unlikely — reactive set only |
| `feed()` line-commit chunk | 2ms median | Yes | Profile `Text.from_ansi()` |
| 100-chunk drain total | 500ms | Yes | Check `sleep(0)` frequency |
| `fuzzy_rank` 50 TurnCandidates | 2ms median | Yes | Already fast; confirmation |
| `_render_results()` 50 turns (single) | 16ms per-iteration | No (warn only) | Move DOM ops to `@work` |
| Keystroke loop median | 16ms per-iteration | No | Debounce `Input.Changed` |
| Timer delivery under 500 chunks | 200ms | Yes | `sleep(0)` is sufficient |
| `watch_scroll_y` per call (method body) | 0.1ms median | Yes | — (trivial) |
| `watch_scroll_y` invocations/100 chunks | ≤ 100 | No | Deduplicate `call_after_refresh` |

---

## §7 — Out of scope

- OSC52 probe latency (one-shot at startup, not a hot path).
- Theme reload timing (benchmarked in `test_perf_instrumentation.py`).
- Widget mount/unmount timing (Textual internals).
- Tool block click-to-toggle (pure state flip, no layout).
