# Services — Resource Management Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-AS-1, M-AS-2, M-AS-5, M-AS-6, M-AS-7, M-AS-8, M-AS-9, M-AS-12
**Test file:** `tests/tui/test_aud_h_services_resource.py`
**Estimated tests:** 24

---

## Summary

Eight medium-priority resource management and correctness issues in core services. M-AS-1 leaves a headless subprocess alive when the session-creation worker crashes after `Popen`. M-AS-2 has no thread-safety assertion on the modal stack mutators. M-AS-5 spawns unbounded raw threads in `ClipboardService`. M-AS-6 does sync file I/O on the event loop without acknowledging the cost. M-AS-7 does O(n²) dead-WeakMethod pruning in `fire`. M-AS-8 double-registers `_on_streaming_end`. M-AS-9 yields to the event loop on every chunk under burst. M-AS-12 calls into a possibly-None spinner during engine preview revert.

---

## M-AS-1 — `create_new_session` leaks subprocess on worker crash

### Problem

`hermes_cli/tui/services/sessions.py:316-353` — after `proc = subprocess.Popen(...)` at line 317, the outer `except Exception` at line 353 logs and returns, but never terminates `proc`. If anything between Popen and `poll_state_until_pid` raises (e.g. an error in `app._session_mgr.poll_state_until_pid`), `proc` becomes a zombie headless process with no cleanup path.

Note: the `proc is None` early-return paths (lines 305-326) are already correctly guarded. The leak is only when code after line 326 raises before the existing `rec is None` cleanup at line 328.

### Fix

Wrap the existing post-Popen block (current lines 327–352, from `rec = self.app._session_mgr.poll_state_until_pid(...)` through the final `safe_call_from_thread(...)` for `on_session_created`) in a try/except that terminates `proc` on unexpected exception, then re-raises so the outer `except Exception` at line 353 logs the traceback. **Do not** restructure the existing `if rec is None:` cleanup (lines 328–348) — it already terminates `proc`; the new wrapper only catches the unhandled cases (poll raises, `_index_add_session_on_loop` raises, `on_session_created` raises).

```python
proc = _sp.Popen(...)
try:
    # existing block unchanged: poll_state_until_pid → if rec is None branch →
    # safe_call_from_thread(_index_add_session_on_loop) → safe_call_from_thread(on_session_created)
    ...
except Exception:
    try:
        proc.terminate()
    except OSError:  # il-ex-1-exempt: best-effort; proc may already be dead
        pass
    raise
```

### Tests (3)

- `test_proc_terminated_when_poll_raises` — `poll_state_until_pid` raises, asserts `proc.terminate()` called
- `test_proc_not_terminated_on_success` — normal path, asserts `proc.terminate()` not called prematurely
- `test_worker_crash_reraises_after_terminate` — exception propagates to outer `except Exception` handler

---

## M-AS-2 — `push_modal`/`pop_modal` lack thread-safety assertion

### Problem

`hermes_cli/tui/app.py:675-714` — both methods are documented as event-loop-only (they mutate `self._modal_stack: list` without any lock), but no assertion enforces it. A concurrent dismiss from a worker thread would silently corrupt the stack list.

### Fix

Add a thread assertion at the top of each method:

```python
def push_modal(self, overlay: object) -> None:
    assert threading.current_thread() is threading.main_thread(), \
        "push_modal must be called on the event loop thread"
    ...

def pop_modal(self, overlay: object) -> None:
    assert threading.current_thread() is threading.main_thread(), \
        "pop_modal must be called on the event loop thread"
    ...
```

Add `import threading` to `app.py` if not already present.

### Tests (4)

- `test_push_modal_on_main_thread_ok` — call from main thread, asserts no AssertionError
- `test_pop_modal_on_main_thread_ok` — call from main thread, asserts no AssertionError
- `test_push_modal_on_worker_thread_raises` — call from a `threading.Thread`, asserts AssertionError
- `test_pop_modal_on_worker_thread_raises` — call from a `threading.Thread`, asserts AssertionError

---

## M-AS-5 — `ClipboardService._spawn` creates unbounded raw threads

### Problem

`hermes_cli/tui/services/clipboard.py:101-138` — `_spawn` creates raw `threading.Thread` objects for each probe/extract clipboard I/O operation (separate from the existing `_executor` which is dedicated to `read_text` with `max_workers=1`). Under rapid paste, threads accumulate without bound: `_in_flight` only tracks the most recent one, and `cancel_in_flight` does not join older threads — it only sets the cancel event and joins `_in_flight` with a 100ms timeout.

### Fix

Add a dedicated, bounded `_probe_executor: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=1)` to `ClipboardService.__init__`, and route `_spawn` through it instead of raw `Thread`. The existing `_executor` for `read_text` is kept separate (different lifetime: per-call vs probe-cancellation semantics). max_workers=1 is sufficient because `cancel_in_flight` is called at the top of `_spawn`, so only one probe should be running anyway. Shut down `_probe_executor` in `close()` alongside `_executor`.

```python
# In __init__:
self._probe_executor: _cf.ThreadPoolExecutor = _cf.ThreadPoolExecutor(max_workers=1)

# In _spawn, replace:
t = threading.Thread(target=_run, daemon=True)
self._in_flight = t
t.start()
# with:
self._probe_executor.submit(_run)
# (keep _in_flight bookkeeping if other code reads it; otherwise drop)

# In close():
self._probe_executor.shutdown(wait=False)
```

If `_in_flight` is read elsewhere (e.g. for the `is_alive()` check in `_spawn` itself), keep a `Future`-based equivalent: store the most recent `Future` and check `not fut.done()`.

### Tests (3)

- `test_spawn_uses_probe_executor_not_raw_thread` — patch `_probe_executor.submit` and `threading.Thread`; call `_spawn`; assert `Thread()` not constructed and `_probe_executor.submit` called once
- `test_spawn_submit_called_with_run_closure` — assert the callable passed to `submit` invokes the `work` argument and dispatches via `_maybe_dispatch`
- `test_close_shuts_down_probe_executor` — call `close()`; assert `_probe_executor.shutdown(wait=False)` invoked

---

## M-AS-6 — `SessionIndex._rmw` does sync file I/O on event loop

### Problem

`hermes_cli/tui/session_manager.py:191-208` — `_rmw` opens, reads, and writes `sessions.json` synchronously. The `allow-sync-io:` comment on line 193 includes the phrase "<1ms on local FS" as part of its justification, but this is untrue on network-mounted home dirs or when the OS flushes. The caller `services/sessions.py:240` invokes `idx._rmw(_set_active, sync=True)` directly on the event loop.

### Fix

Two-part:
1. In `session_manager.py:193`, edit the `allow-sync-io:` justification to remove the false "<1ms on local FS" phrase. Keep the `allow-sync-io:` token and the rest of the justification intact (it's the IL-gate marker — removing the token would re-flag the line). Replace with neutral wording, e.g. `allow-sync-io: flock-locked read-modify-write — fast on local FS but may stall on networked home dirs; "a+" creates file if absent, eliminating TOCTOU on first write; cross-process atomicity requires holding lock across full read+write cycle`.
2. In `services/sessions.py` `switch_to_session` (around line 240), wrap the `idx._rmw(_set_active, sync=True)` call site (NOT `_rmw` itself) with a monotonic-clock measurement and log a warning if elapsed wall time exceeds 10ms:

```python
import time as _time  # at top of file if not already imported
...
_t0 = _time.monotonic()
idx._rmw(_set_active, sync=True)   # sync=True -> skip debounce, write inline
_dt_ms = (_time.monotonic() - _t0) * 1000
if _dt_ms > 10:
    _log.warning("switch_to_session: _rmw took %.1fms (event loop blocked)", _dt_ms)
```

Full offload to a worker is a larger change deferred to a future spec.

### Tests (2)

- `test_switch_to_session_warns_when_rmw_slow` — patch `time.monotonic` in `services/sessions.py` to return values 50ms apart; call `switch_to_session`; assert `_log.warning` invoked with a message containing "event loop blocked"
- `test_switch_to_session_no_warning_when_fast` — patch `time.monotonic` to return values 1ms apart; assert no `_log.warning` call mentioning "event loop blocked"

---

## M-AS-7 — `AgentLifecycleHooks.fire` is O(n²) on dead-WeakMethod pruning

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py:144-156` — for each dead WeakMethod found during the loop, it rebuilds the entire bucket list via list comprehension:

```python
self._registrations[transition] = [
    r for r in self._registrations[transition] if r is not reg
]
```

With N hooks registered and K dead, this is O(N×K). Under rapid mount/unmount cycles, K can equal N-1.

### Fix

Collect dead entries into a set during the loop; prune once afterward:

```python
dead: set[object] = set()
for reg in bucket:
    cb_ref = reg._cb_ref
    if isinstance(cb_ref, weakref.WeakMethod):
        cb = cb_ref()
        if cb is None:
            dead.add(reg)
            continue
    ...

if dead:
    self._registrations[transition] = [
        r for r in self._registrations[transition] if r not in dead
    ]
```

### Tests (3)

- `test_fire_prunes_dead_weakmethods` — register 3 WeakMethods, GC 2, fire; assert `_registrations` has 1 entry
- `test_fire_prunes_in_single_pass` — monkeypatch list comprehension; assert it's called at most once per fire invocation regardless of dead count
- `test_fire_with_no_dead_entries_no_prune` — all alive; assert `_registrations[transition]` list identity unchanged

---

## M-AS-8 — `_on_streaming_end` registered twice (double-call on turn end)

### Problem

`hermes_cli/tui/app.py:1776-1778` — `_on_streaming_end` is registered for both `on_streaming_end` AND `on_turn_end_any` as a safety net. The sentinel introduced in AUD-C (H-AS-5) ensures `on_streaming_end` fires reliably even on aborted turns, making the `on_turn_end_any` registration redundant. Under normal operation the handler fires twice per turn: once for `on_streaming_end`, once for `on_turn_end_any`.

### Fix

Remove the line `h.register("on_turn_end_any", self._on_streaming_end, owner=self, priority=50, name="streaming_end_safety")` (currently line 1778 of `app.py`). Keep the `on_streaming_end` registration on line 1777.

### Tests (3)

- `test_on_streaming_end_fires_once_per_turn` — simulate a full turn, assert handler called exactly once
- `test_on_streaming_end_fires_once_on_abort` — simulate aborted turn (sentinel path), assert handler called once
- `test_turn_end_any_not_wired_to_streaming_end` — inspect `_registrations["on_turn_end_any"]`; assert `_on_streaming_end` not in it

---

## M-AS-9 — `consume_output` yields on every chunk (burst throughput)

### Problem

`hermes_cli/tui/services/io.py:163` — `await asyncio.sleep(0)` runs after every chunk processed. Under burst (model outputting 50+ chunks/frame), this yields 50 times per render frame, multiplying event-loop overhead by the burst size.

### Fix

Hoist a chunk counter outside the `while True:` loop (around line 70, adjacent to `_first_chunk_in_turn`). On the chunk-dispatch path only (after `with measure("io.consume_chunk", ...)` completes), increment the counter and yield with `await asyncio.sleep(0)` only when `counter % 4 == 0`. Leave the sentinel-branch `continue` paths unchanged — they already yield implicitly via `await app._output_queue.get()` on the next iteration.

```python
_first_chunk_in_turn: bool = True
_chunk_yield_counter: int = 0          # M-AS-9
while True:
    try:
        chunk = await app._output_queue.get()
        if chunk is _TURN_ABORT_SENTINEL:
            ...
            continue
        if chunk is None:
            ...
            continue
        # ... existing chunk dispatch through line 162 ...
        _chunk_yield_counter += 1                    # M-AS-9
        if _chunk_yield_counter % 4 == 0:            # M-AS-9
            await asyncio.sleep(0)
    except ...
```

The current unconditional `await asyncio.sleep(0)` at line 163 is replaced by the conditional yield. No "post-loop" yield exists because the loop is infinite (`while True`). Starvation risk for the trailing 1–3 chunks of a burst is bounded by the next `await app._output_queue.get()`, which always yields.

### Tests (3)

- `test_yield_every_4_chunks` — feed 8 chunks via a fake queue, patch `asyncio.sleep` to count calls; assert `sleep(0)` called exactly 2 times during chunk dispatch (not counting any queue-get suspensions)
- `test_yield_not_called_for_first_three_chunks` — feed 3 chunks; assert `sleep(0)` invocations from the chunk-dispatch path is 0 (counter at 3, 3 % 4 != 0)
- `test_yield_batching_does_not_drop_chunks` — feed 7 chunks; assert all 7 reach `engine.feed` (or the per-chunk dispatch site) in order

---

## M-AS-12 — `_revert_engine` calls spinner when `_svc_spinner` is None

### Problem

`hermes_cli/tui/services/commands.py:793` — `_revert_engine` closure calls:

```python
app._svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))
```

The guard `if getattr(app, "_unmounting", False): return` only catches the teardown-started state. If teardown order changes and `_svc_spinner` is set to `None` before `_unmounting` is set to `True`, this raises `AttributeError`.

### Fix

Add a `None` guard before the spinner call:

```python
def _revert_engine() -> None:
    if getattr(app, "_unmounting", False):
        return
    svc_spinner = getattr(app, "_svc_spinner", None)
    if svc_spinner is None:
        return
    ...
    svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))
```

### Tests (3)

- `test_revert_engine_no_crash_when_spinner_none` — sets `app._svc_spinner = None`, calls `_revert_engine`, asserts no exception
- `test_revert_engine_calls_spinner_when_available` — sets `app._svc_spinner` to a mock, asserts `drawbraille_show_hide` called
- `test_revert_engine_returns_early_on_unmounting` — sets `app._unmounting = True`, asserts `drawbraille_show_hide` not called

---

## Implementation order

1. **M-AS-7** — O(n²) prune fix; pure internal change, zero API impact
2. **M-AS-12** — `None` guard; one-liner, no dependencies
3. **M-AS-8** — remove redundant registration; requires AUD-C (H-AS-5 sentinel) to be live (already merged)
4. **M-AS-2** — thread assertions; must land before M-AS-5 (tests reference threading)
5. **M-AS-5** — clipboard executor; independent of above but benefits from M-AS-2 test patterns
6. **M-AS-9** — yield batching; touches io.py, same file as AUD-C changes (verify no conflict)
7. **M-AS-6** — latency warning; read-only behaviour change
8. **M-AS-1** — subprocess termination; most invasive, touches worker body

---

## Test file layout

```python
# tests/tui/test_aud_h_services_resource.py

class TestProcLeakOnWorkerCrash:   # 3 tests  (M-AS-1)
class TestModalThreadGuard:        # 4 tests  (M-AS-2)
class TestClipboardExecutor:       # 3 tests  (M-AS-5)
class TestRmwLatencyWarning:       # 2 tests  (M-AS-6)
class TestLifecycleHooksPrune:     # 3 tests  (M-AS-7)
class TestStreamingEndOnce:        # 3 tests  (M-AS-8)
class TestConsumeOutputBatching:   # 3 tests  (M-AS-9)
class TestRevertEngineSpinnerGuard:# 3 tests  (M-AS-12)
# Total: 24 tests
```

All tests use `types.SimpleNamespace` or focused mocks. No full app mounts required.
