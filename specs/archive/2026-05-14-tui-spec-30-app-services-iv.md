# TUI Spec 30 — App / Services IV: `_track_timer` deregister discipline + lifecycle completeness

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/audit-v4-2026-05-14/app_services.md` (SVC4-1..16) + `/home/xush/.hermes/2026-05-14-tui-deep-audit-v4.md` theme 2 (Registry-without-discipline).
**Severity:** HIGH (SVC4-1..4); MED (SVC4-5..12); LOW (SVC4-13..16)
**Test file:** `tests/tui/test_app_services_iv.py`
**Estimated tests:** ~33 new stubs + 1 invariant-gate addition (ILTIMER-2) in `test_invariants.py`

---

## Summary

Spec 24 introduced `_track_timer` (SVC3-3), a per-app timer registry swept on
`on_unmount`. Producers wire timers in but **no consumer deregisters on
natural fire**, and three sibling registries (service teardown loop,
`AppScheduler.after`, `commands._revert_timers`) bypass the chokepoint. The
audit slice surfaces three clusters of survivors:

1. **`_track_timer` discipline (SVC4-1, SVC4-2, SVC4-8, SVC4-9, SVC4-14).**
   `AppScheduler.after` and `_revert_timers` bypass `_track_timer`; the
   `BashService` watchdog (and 6+ other one-shot producers) append-and-
   never-remove. `_track_timer(... name=...)` is plumbed but no caller passes
   `name=`, so the on_unmount log lines are opaque.

2. **Socket / worker / PID lifecycle (SVC4-3, SVC4-5, SVC4-11, SVC4-12).**
   `_NotifyListener` still has a 1s teardown stall window between bind and
   `_sock` assignment. `io_boundary.cancel_all` SIGTERMs but never escalates
   to SIGKILL; `services/sessions.py` `_sp.Popen` paths bypass `_live_child_pids`
   entirely and orphan the spawn on failure. The notify executor shuts down
   with `wait=False` against non-daemon worker threads.

3. **IO boundary correctness (SVC4-4, SVC4-7, SVC4-15) + service teardown
   loop completeness (SVC4-10).** `IOService._send_flush` head-drop loses a
   chunk silently with no counter increment. `io_boundary.cancel_all`'s
   `cancel_group(app, "io_boundary")` works only because every dispatch is
   `app.run_worker` — load-bearing but undocumented. `OutputJSONLWriter._row_count`
   increments are outside the rotate lock. The hardcoded teardown tuple at
   `app.py:1132` omits `_svc_feedback`, `_svc_clipboard`, `_svc_plan`.

§Refactor TM-1 promotes `_track_timer` to a context-manager / decorator
`TimerHandle` that auto-deregisters on both natural fire and cancel.
§Invariant gate ILTIMER-2 asserts (a) every `set_timer`/`set_interval` in
`services/*.py` AND `app.py` is wrapped by `TimerHandle` or carries
`# il-timer-2-exempt`, and (b) every `self._svc_*` attribute set in
`HermesApp.__init__`/`on_mount` is covered by the teardown loop.

Order this spec **after** Spec 25 (gate widening landed) and **before**
the v4 widget/streaming specs, because TM-1 is the chokepoint that those
specs will rely on.

---

## SVC4-1 [HIGH] `AppScheduler.after` and `commands._revert_timers` bypass `_track_timer`

### Problem

`hermes_cli/tui/services/feedback.py:156`:
```python
def after(self, delay: float, cb: Callable[[], None]) -> CancelToken:
    timer = self._app.set_timer(delay, cb)  # il-timer-exempt: handle returned as CancelToken and cancelled by caller
    return _TimerCancelToken(timer)
```

`FeedbackService.shutdown()` (L579-592) iterates `self._active` and stops the
inner `state.token` for each, but the underlying Timer was never appended to
`app._app_timers`. The shutdown ordering today (`hooks.shutdown()` at
app.py:1127 before the service teardown loop at L1132) makes this benign,
but any future re-ordering loses the safety net. Worse: a flash with
`duration>>1.5s` (the status-error 10s flashes, compaction warnings
duration=8.0, error banner duration=9999) that has already moved to the
`_history` of expired tokens is invisible to both `_active` iteration and
the `_app_timers` sweep.

`hermes_cli/tui/services/commands.py:478, 705` append to a hand-rolled
`self._revert_timers: list[Any]` (commands.py:50). The service `teardown()`
(L52-59) stops each, but the revert callbacks (`_revert_sdf` at L473,
`_revert_engine` at the L705 site) mutate
`app._svc_spinner.drawbraille_show_hide(...)` and `app.query_one(_DO)` —
both of which crash mid-teardown if the callback fires between `teardown()`
clearing the list and the actual unmount sweep.

### Fix

1. **`AppScheduler.after`** — Route through `_track_timer`. Replace the body:
   ```python
   def after(self, delay: float, cb: Callable[[], None]) -> CancelToken:
       timer = self._app._track_timer(delay, cb, name="scheduler.after")
       return _TimerCancelToken(timer)
   ```
   Drop the `# il-timer-exempt` tag; ILTIMER-2 will enforce.
2. **`commands.py:478, 705`** — Replace `app.set_timer(...)` with
   `app._track_timer(...)` and keep the `self._revert_timers.append(...)`
   so service-level teardown still cancels early. Also wrap the inner
   callbacks (`_revert_sdf`, `_revert_engine`) with an unmount guard:
   ```python
   def _revert_sdf() -> None:
       if getattr(app, "_unmounting", False):
           return
       ov.animation = _overlay_config().animation
       app._svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))
   ```
3. After §TM-1 lands, migrate both sites to `TimerHandle` context-manager
   form (see §Refactor TM-1).

> **Prerequisite from Spec 28 (SKN4-10):** Before dropping the standalone `cache_clear()` call in SVC4-1, verify Spec 28's SKN4-10 has landed and the registration is in place. `_clear_rgb_cached` is registered in `_register_animation_skin_consumers()` (animation.py). This function is called at `ThemeService.__init__` time and (after SKN4-10 from Spec 28) also at animation module load. Verify `grep -n '_clear_rgb_cached' hermes_cli/tui/services/theme.py hermes_cli/tui/animation.py` shows the registration call before removing the standalone `cache_clear()` call.

### Tests (3)
- `test_app_scheduler_after_registered_in_app_timers` — call
  `AppScheduler(app).after(1.0, lambda: None)`; assert the handle is in
  `app._app_timers`.
- `test_revert_sdf_guard_on_unmount` — schedule `_revert_sdf` via
  `commands.handle_anim_command("sdf foo")`; set `app._unmounting = True`;
  fire the callback directly; assert `drawbraille_show_hide` is not called.
- `test_feedback_long_duration_swept` — call `FeedbackService.flash(...,
  duration=10.0)`; mock clock past expiry; call `app.on_unmount()`; assert
  no leftover Timer in `app._app_timers`.

---

## SVC4-2 [HIGH] `_track_timer` never deregisters on natural fire — `_app_timers` grows unbounded

### Problem

`hermes_cli/tui/app.py:1292-1301`:
```python
def _track_timer(self, delay: float, callback: object, *, name: "str | None" = None) -> object:
    timer = self.set_timer(delay, callback, name=name)
    self._app_timers.append(timer)
    return timer
```

The handle stays in `_app_timers` until `on_unmount` sweeps. One-shot
producers (`bash_service.py:53`, `lifecycle_hooks.py:262,287`,
`app_hooks.py:94,119`, `theme.py:367`, `context_menu.py:364`,
`sessions.py:92` debounce) fire once and leave a dead Timer in the list.
After N bash commands × ~3 one-shot timers/turn, `_app_timers` holds 3N
dead entries. Concrete impact: shutdown sweep walks O(N) timers in
`app.py:1154-1159`, each `.stop()` on an already-dead timer is a no-op but
the per-call `try/except` adds measurable latency for 5k+ entry sessions.

Compare to `ManagedTimerMixin._replace_timer` (`widgets/managed_timer_mixin.py`)
which removes the entry on replacement; `_track_timer` has no equivalent
discipline.

### Fix

Wrap the callback with a self-deregistering shim. See §Refactor TM-1 for
the full `TimerHandle` design; the minimal patch (independent of TM-1):
```python
def _track_timer(self, delay: float, callback: object, *, name: "str | None" = None) -> object:
    handle_holder: list = []
    def _wrapped() -> None:
        try:
            callback()
        finally:
            try:
                self._app_timers.remove(handle_holder[0])
            except (ValueError, IndexError):
                pass
    timer = self.set_timer(delay, _wrapped, name=name)
    handle_holder.append(timer)
    self._app_timers.append(timer)
    return timer
```

Caveat: `set_interval` callers (one in `services/sessions.py:100`) must NOT
use this wrapper — recurring timers must stay in the registry across fires.
TM-1's API separates `TimerHandle.one_shot(...)` from `TimerHandle.interval(...)`.

> **Transition note:** SVC4-2's minimal patch (`handle_holder`) is a stepping
> stone: it stores the Textual Timer directly. §TM-1 replaces this with
> `TimerHandle.one_shot`, where the holder stores a `TimerHandle` object (not a
> raw Timer) and `stop()` on the handle deregisters the timer. The two code
> blocks describe two phases of the same fix; TM-1 supersedes SVC4-2's minimal
> patch in Phase B.

### Tests (2)
- `test_track_timer_self_deregisters_on_fire` — schedule 100 `_track_timer`
  one-shots; advance fake clock past delays; assert
  `len(app._app_timers) == 0`.
- `test_track_timer_callback_exception_still_deregisters` — schedule a
  `_track_timer` whose callback raises; assert callback exception
  propagates AND `app._app_timers` is empty after fire.

---

## SVC4-3 [HIGH] `_NotifyListener.stop()` does not interrupt blocked `accept()` — 1s teardown stall

### Problem

`hermes_cli/tui/session_manager.py:319-345`. The race:
```
srv.bind(...)       # L333
srv.listen(4)       # L334
srv.settimeout(1.0) # L343
with self._lock:
    self._sock = srv   # L344-345
```

Between `srv.listen(4)` and the `_sock` assignment, `stop()` can fire,
set `_stop_event`, and read `self._sock is None` — close is a no-op.
The listener thread then proceeds to L347 `while not self._stop_event.is_set()`
(False → True path is safe), but if `_stop_event` flips during the gap
between the loop's `is_set()` check and entering `srv.accept()`, accept()
blocks for the full 1s timeout.

SVC3-10 fixed the UI-surface bind-failure path but left this race
unaddressed.

### Fix

Assign `self._sock = srv` **before** `srv.listen(4)` under the lock. The
socket is valid post-bind; `listen()` is non-blocking; if `stop()` races
between assignment and listen, `srv.close()` will interrupt listen() with
`OSError` which the existing `except OSError: break` at L352 handles.

```python
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
try:
    srv.bind(self._socket_path)
except OSError:
    ...  # existing UI-surface handling
    return
with self._lock:
    self._sock = srv     # now visible to stop() before any blocking call
try:
    srv.listen(4)
except OSError:           # stop() may have raced
    return
srv.settimeout(1.0)
```

> **Two distinct handlers:** The new outer `try/except OSError: return` at
> `srv.listen(4)` handles the race where `stop()` closes the socket before
> `listen()` returns. This is a NEW handler. The existing `except OSError: break`
> at L352 (inside the accept loop) handles errors on `srv.accept()` — a different
> call site. Both handlers are correct and non-overlapping.

### Tests (2)
- `test_notify_listener_stop_during_bind_window` — patch
  `socket.socket.listen` to sleep 0.5s; call `_NotifyListener.start()`;
  within 10ms call `.stop()`; assert thread joins within 200ms (not
  1000ms+).
- `test_notify_listener_normal_teardown_unchanged` — sanity check: start,
  100ms idle, stop; assert thread joins within 1.1s (allows existing
  timeout path).

---

## SVC4-4 [HIGH] `IOService._send_flush` head-drop loses prose chunk silently

### Problem

`hermes_cli/tui/services/io.py:191-218`. Three issues:
1. `await asyncio.sleep(0)` yields the loop once per attempt; 3 attempts =
   at most 3 consumer drains. For `maxsize=64` saturated by emoji stream,
   rarely enough.
2. Head-drop discards the chunk the consumer was about to read. If the
   consumer drains once between drop and sentinel put, the dropped chunk
   is permanently lost. WARNING log fires but `_queue_probe.record_drop`
   (L173 path) does NOT — head-drop is a separate path with no counter.
3. If the dropped chunk was the start-of-turn chunk, `_first_chunk_in_turn`
   stays True; the next chunk re-fires `on_streaming_start` even though
   some prose already shipped.

### Fix

```python
async def _send_flush() -> None:
    sent = False
    # SVC4-4: longer retry window — 50ms total — before head-drop.
    for _attempt in range(10):
        try:
            app._output_queue.put_nowait(None)
            sent = True
            break
        except asyncio.QueueFull:
            await asyncio.sleep(0.005)
    if not sent:
        try:
            dropped = app._output_queue.get_nowait()
            app._output_queue.put_nowait(None)
            # SVC4-4: count this drop too — same accounting as normal-full path.
            try:
                app._queue_probe.record_drop()
            except AttributeError:
                pass
            _log.warning(
                "IOService._send_flush: dropped 1 chunk (size=%d) to make room for sentinel",
                len(dropped) if dropped else 0,
            )
        except asyncio.QueueEmpty:
            ...
```

The `_first_chunk_in_turn` race is separately surfaced: when
`consume_output` drains the sentinel without seeing a preceding non-None
chunk in this turn, leave `_first_chunk_in_turn=False` (already shipped a
chunk) — but reading `consume_output` shows it only flips on the
**non-None** branch (services/io.py:62-138). The lost chunk means the next
chunk re-flips it. Mitigation: increment a `_io_dropped_chunks_this_turn`
counter in `_send_flush`; on the next non-None chunk in `consume_output`,
if `_first_chunk_in_turn` AND `_io_dropped_chunks_this_turn > 0`, treat it
as continuation (`_first_chunk_in_turn = False; counter = 0`).

> **Counter spec:** Declare `_io_dropped_chunks_this_turn: int = 0` as an
> `IOService` instance attribute (in `__init__`). Reset to 0 at the start of
> each new turn (in `consume_output` when the NOT `_first_chunk_in_turn` branch
> fires the `on_streaming_start` signal, or on turn-end sentinel processing).
> The counter is single-threaded (event-loop only) so no lock is needed.

### Tests (4)
- `test_send_flush_drop_increments_counter` — fill queue to maxsize; call
  flush; assert `_queue_probe.record_drop` was called once.
- `test_send_flush_retry_drains_queue` — fill queue, schedule consumer to
  drain 5 chunks over 30ms; assert flush succeeds without head-drop.
- `test_first_chunk_in_turn_continuation_after_drop` — flush drops a
  chunk, then a non-None chunk arrives; assert `on_streaming_start` is
  not re-fired in this turn.
- `test_io_dropped_counter_resets_per_turn` — flush drops one chunk
  (`_io_dropped_chunks_this_turn` == 1); sentinel received (turn end);
  next non-None chunk arrives; assert `_io_dropped_chunks_this_turn == 0`
  and `on_streaming_start` is not re-fired.

---

## SVC4-5 [MED] `safe_run` PID tracking — cancellation race + missing SIGKILL escalation

### Problem

`hermes_cli/tui/io_boundary.py:296-322`. The PID is added to
`_live_child_pids` *after* `Popen` returns (L308). Between L292
(`is_cancelled` check) and L307 (`_pids_lock` acquire), the worker can be
cancelled — `cancel_all` reads `_live_child_pids` and finds nothing to
SIGTERM. The child runs to completion ignoring cancellation.

Separately, `cancel_all` (L537-550) issues SIGTERM with no SIGKILL
follow-up. A child with `signal(SIGTERM, SIG_IGN)` (e.g. yt-dlp,
shell-wrapped tasks) outlives the parent.

### Fix

1. Add the PID **before** Popen returns — not possible since PID isn't
   known. Instead, move the cancellation check *after* the add:
   ```python
   proc = subprocess.Popen(...)
   with _pids_lock:
       _live_child_pids.add(proc.pid)
   # SVC4-5: re-check cancellation now that the PID is tracked.
   if w.is_cancelled:
       proc.terminate()
       try:
           proc.wait(timeout=0.5)
       except subprocess.TimeoutExpired:
           proc.kill()
       with _pids_lock:
           _live_child_pids.discard(proc.pid)
       return
   ```
2. In `cancel_all`, after SIGTERM, escalate to SIGKILL on stragglers:
   ```python
   def cancel_all(app: "App") -> None:
       app.workers.cancel_group(app, "io_boundary")
       with _pids_lock:
           pids = set(_live_child_pids)
       for pid in pids:
           try:
               os.kill(pid, signal.SIGTERM)
           except ProcessLookupError:
               pass
       time.sleep(0.3)
       survivors = []
       for pid in pids:
           try:
               os.kill(pid, 0)        # probe
               survivors.append(pid)
           except ProcessLookupError:
               pass
       for pid in survivors:
           try:
               os.kill(pid, signal.SIGKILL)
           except ProcessLookupError:
               pass
       if survivors:
           _log.info("cancel_all: SIGKILL'd %d stragglers", len(survivors))
   ```

> **Thread context for `time.sleep(0.3)`:** `cancel_all` is called from
> `HermesApp.on_unmount` which runs on the event-loop thread. The
> `time.sleep(0.3)` blocks this thread briefly during teardown — acceptable
> because the TUI is shutting down and no further rendering occurs. If
> `cancel_all` is ever called mid-session (e.g., from an interrupt handler),
> refactor to `asyncio.sleep(0.3)` inside an `async` coroutine. For now, the
> teardown-only call site makes the sleep safe.

### Tests (2)
- `test_safe_run_cancel_after_popen_kills_child` — patch `Popen` to return
  a real `sleep 5` process; pre-set `worker.is_cancelled = True` on the
  cancellation re-check path; assert child dies within 1s.
- `test_cancel_all_escalates_to_sigkill` — spawn `python -c "import
  signal,time; signal.signal(15, signal.SIG_IGN); time.sleep(30)"`; call
  `cancel_all`; assert process dead within 1.5s.

---

## SVC4-6 [MED] `SessionIndex.write()` `_pending_write_timer` assignment outside `_thread_lock`

### Problem

`hermes_cli/tui/session_manager.py:81-92`. The `is None` check is under
the lock (L84), but the `_pending_write_timer = app._track_timer(...)`
assignment (L92) is outside. Two concurrent `write()` calls can both
observe `None` and schedule two timers; the second overwrites the
reference but the first stays in `app._app_timers` (compounds SVC4-2).

Also: `_flush_index` (L94-102) calls `self._write_sync(data)` on the
event loop thread. Tagged `# allow-sync-io` (L123); fcntl on local FS is
sub-millisecond, but on NFS the flock can stall seconds.

### Fix

Move the assignment inside the lock. `_track_timer` does not block;
calling it inside the lock is safe.

```python
def write(self, data: dict) -> None:
    app = self._app
    with self._thread_lock:
        self._pending_data = data
        self._dirty = True
        if self._pending_write_timer is not None:
            return
        if app is None or getattr(app, "_unmounting", False):
            self._pending_data = None
            self._dirty = False
            self._write_sync(data)   # still inside lock — keeps debounce coherent
            return
        self._pending_write_timer = app._track_timer(0.2, self._flush_index, name="session_index.flush")
```

The NFS hazard is out of scope for this spec — surface in a follow-up
("migrate `_write_sync` to `safe_write_file` worker"). Add a TODO comment
referencing the deferred work.

### Tests (1)
- `test_session_index_write_concurrent_single_timer` — call `write()`
  from 10 threads simultaneously; assert exactly one timer in
  `app._app_timers` during the debounce window.

---

## SVC4-7 [MED] `io_boundary.cancel_all` `cancel_group` contract is fragile

### Problem

`hermes_cli/tui/io_boundary.py:539`:
```python
app.workers.cancel_group(app, "io_boundary")
```

Works because `_dispatch_worker` (L217-220) calls `app.run_worker(...)`
— so the worker is owned by the App node. If any future call site uses
`caller.run_worker(...)` (a Widget caller), the worker attaches to that
widget, and `cancel_group(app, "io_boundary")` silently misses it.

### Fix

1. Add a docstring + comment block at `_dispatch_worker` (io_boundary.py:217)
   declaring the contract:
   ```python
   def _dispatch_worker(app, body):
       # SVC4-7: io_boundary workers MUST be dispatched against the App node
       # so cancel_all's app.workers.cancel_group(app, "io_boundary") can
       # cancel them. Calling caller.run_worker(...) on a Widget makes the
       # worker invisible to cancel_all. ILTIMER-2 sister gate (this spec)
       # asserts the io_boundary worker dispatch site uses app.run_worker.
       ...
   ```
2. Add a static AST check in the gate: every `run_worker(..., group="io_boundary")`
   call in `io_boundary.py` is on a receiver named `app`.

### Tests (1)
- `test_io_boundary_workers_dispatched_on_app` — AST walk: every
  `Call(func=Attribute(attr="run_worker"))` in `io_boundary.py` whose
  kwargs include `group="io_boundary"` has receiver `Name("app")`.

---

## SVC4-8 [MED] `BashService._watchdog_running` is dead-defensive code that leaks a timer per command

### Problem

`hermes_cli/tui/services/bash_service.py:51-64`. The watchdog fires 1.5s
after `run()` to clear `_running` if `_proc` never set. In production, the
worker thread sets `_proc` within microseconds, OR the `safe_call_from_thread`
finally clears `_running` synchronously — so the watchdog branch only fires
when `@work` dispatch itself fails (effectively dead).

Each invocation leaks one Timer entry (compounds SVC4-2).

### Fix

Two acceptable resolutions:
1. **Remove the watchdog.** The `@work` dispatch failure mode is so rare
   that a noisy log line on the next bash attempt is acceptable. Replace
   with a direct check in `run()`:
   ```python
   if self._running:
       # SVC4-8: removed watchdog — @work dispatch failure now surfaces on
       # the next run() attempt rather than via a 1.5s defensive timer.
       pass
   ```
2. **Keep but self-deregister.** Use `TimerHandle.one_shot(...)` (§TM-1)
   so the leak goes away. Add an `_unmounting` guard to the watchdog body.

Prescribed: option 1 (remove). Smaller surface; the defensive path was
authored before the safer `safe_call_from_thread` finally chain existed.

### Tests (1)
- `test_bash_service_no_watchdog_timer` — call `BashService.run("echo
  hi")` (with mocked worker); assert `app._app_timers` is empty (no
  watchdog appended).

---

## SVC4-9 [MED] `ClipboardService._probe_timer` is `threading.Timer` (non-daemon) — blocks process exit

### Problem

`hermes_cli/tui/services/clipboard.py:94`:
```python
self._probe_timer = threading.Timer(timeout, lambda: _maybe_dispatch(False))
```

`threading.Timer` inherits `Thread` with `daemon=False`. A pending probe
with `timeout=8.0` keeps the process alive 8s after Ctrl+C if no one
calls `cancel_in_flight()` during shutdown. `HermesApp.on_unmount` does
not call it; `_svc_clipboard` is missing from the teardown loop (also
covered by SVC4-10).

### Fix

1. Set `daemon=True` after construction:
   ```python
   self._probe_timer = threading.Timer(timeout, lambda: _maybe_dispatch(False))
   self._probe_timer.daemon = True   # SVC4-9: don't block process exit
   self._probe_timer.start()
   ```
2. Add a `teardown()` to `ClipboardService` that calls `cancel_in_flight()`,
   and add `_svc_clipboard` to the teardown loop (SVC4-10).

> **`threading.Timer` vs. `TimerHandle`:** `ClipboardService._probe_timer` is a
> raw `threading.Timer` (not Textual's `set_timer`). `TimerHandle` wraps only
> Textual timers; it does NOT apply here. The `daemon=True` fix is standalone.
> Separately, add a `teardown()` method to `ClipboardService` that calls
> `cancel_in_flight()` so the teardown loop handles it.

### Tests (1)
- `test_clipboard_probe_timer_daemon` — call `service.probe(...)` with
  `has_clipboard_image` patched to sleep 10s; immediately read
  `service._probe_timer.daemon` → True.

---

## SVC4-10 [MED] `HermesApp.on_unmount` service-teardown loop is a hardcoded tuple

### Problem

`hermes_cli/tui/app.py:1132-1136`:
```python
for _svc_attr in (
    "_svc_theme", "_svc_spinner", "_svc_io", "_svc_tools",
    "_svc_browse", "_svc_sessions", "_svc_context", "_svc_commands",
    "_svc_bash", "_svc_watchers", "_svc_keys",
):
```

Missing: `_svc_feedback`, `_svc_clipboard`, `_svc_plan`. Adding a new
service requires touching this list — no discovery, no gate.

### Fix

Replace the hardcoded tuple with attribute discovery. Maintain a
`self._services: list[str]` populated by `__init__` for explicit ordering.
No fallback is needed because the ILTIMER-2 sister gate
(`test_services_teardown_coverage`) asserts every `_svc_*` attribute
assignment in `HermesApp` is in `self._services`; any omission fails CI
before it can reach production.

```python
# SVC4-10: service teardown discovery — explicit ordered list registered at
# __init__ time; this is the single source of truth.
# Each entry is the attribute name on HermesApp.
for _svc_attr in self._services:
    _svc = getattr(self, _svc_attr, None)
    if _svc is None:
        continue
    try:
        _svc.teardown()
    except Exception:  # il-ex-1-exempt: best-effort teardown
        logger.exception("AppService.teardown failed for %s", _svc_attr)
```

In `HermesApp.__init__`, after every `self._svc_xxx = SomeService(self)`,
append to `self._services`. Add ILTIMER-2 sister gate: every
`AppService`-subclass attribute (matching `^_svc_`) assigned in
`HermesApp.__init__` or `on_mount` is in `self._services`.

> **Init order:** `self._services: list[str] = []` must be assigned at the
> VERY TOP of `HermesApp.__init__`, before `super().__init__()`, so that any
> event-loop callbacks triggered by Textual's `App.__init__` (e.g., early screen
> push) can safely access the attribute. Services themselves are constructed
> AFTER `super().__init__()` returns.

### Tests (2)
- `test_all_services_in_teardown_list` — for each instance attribute
  matching `^_svc_` that is an `AppService` instance, assert it appears
  in `app._services`.
- `test_feedback_clipboard_plan_torn_down` — instantiate app; spy on
  `_svc_feedback.teardown`, `_svc_clipboard.teardown`, `_svc_plan.teardown`;
  call `on_unmount`; assert each was called exactly once.

---

## SVC4-11 [MED] `_NotifyListener._executor.shutdown(wait=False)` leaves non-daemon worker threads alive

### Problem

`hermes_cli/tui/session_manager.py:305, 327`. `ThreadPoolExecutor(max_workers=4,
thread_name_prefix="notify-")` defaults to non-daemon worker threads.
`stop()` calls `shutdown(wait=False)`; in-flight `_handle(conn)` workers
keep the process alive briefly.

### Fix

Use `initializer=` to mark workers daemon:
```python
def _make_daemon():
    threading.current_thread().daemon = True
self._executor = ThreadPoolExecutor(
    max_workers=4,
    thread_name_prefix="notify-",
    initializer=_make_daemon,
)
```

Alternative: in `stop()`, call `shutdown(wait=True, timeout=0.2)` (Python
3.9+: `cancel_futures=True`). Prescribed: daemon path — cleaner and
matches the "fire-and-forget IPC" intent.

### Tests (1)
- `test_notify_listener_workers_daemon` — start listener; submit one
  long-running handler (patch `_handle` to sleep 2s); call `stop()`;
  assert all `notify-*` threads have `daemon=True`.

---

## SVC4-12 [MED] `services/sessions.py` `_sp.Popen` bypasses `_live_child_pids`; orphans failed spawns

### Problem

`hermes_cli/tui/services/sessions.py:279-283, 459-463`. Both
`create_new_session` and `reopen_orphan_session` use `_sp.Popen(...,
start_new_session=True)` directly. If `poll_state_until_pid` fails
(L290 `rec is None`), the worker cleans up the git worktree but does NOT
kill the spawned headless child. The `Popen` object drops out of scope
with the child still running.

### Fix

Capture and terminate on failure:
```python
try:
    proc = _sp.Popen(
        [_sys.argv[0], "--headless", "--worktree-session-id", new_id],
        cwd=str(worktree_path),
        start_new_session=True,
    )
except OSError as exc:
    ...
    return
rec = self.app._session_mgr.poll_state_until_pid(new_id, timeout=3.0)
if rec is None:
    # SVC4-12: kill the orphan headless spawn before cleaning up worktree
    try:
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
        except _sp.TimeoutExpired:
            proc.kill()
    except OSError:  # il-ex-1-swallow: process may have died on its own
        pass
    ...
```

Apply same pattern at L459-463 (`reopen_orphan_session`).

### Tests (2)
- `test_create_new_session_orphan_killed_on_failure` — patch
  `poll_state_until_pid` to return None; spy on `proc.terminate`; call
  the worker; assert `terminate()` invoked.
- `test_reopen_orphan_session_kills_failed_spawn` — same as above for
  `reopen_orphan_session`.

---

## SVC4-13 [LOW] `_inc_active_media` / `_dec_active_media` use `assert` for thread contract

### Problem

`hermes_cli/tui/app.py:1280, 1287`. `assert threading.current_thread() is
threading.main_thread(), ...` — stripped under `python -O` or
`PYTHONOPTIMIZE=1`. Contract enforcement disappears silently.

### Fix

```python
def _inc_active_media(self) -> None:
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("_active_media_count: event-loop only (SVC4-13)")
    self._active_media_count += 1

def _dec_active_media(self) -> None:
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("_active_media_count: event-loop only (SVC4-13)")
    self._active_media_count = max(0, self._active_media_count - 1)
```

### Tests (1)
- `test_inc_active_media_rejects_worker_thread` — patch
  `threading.current_thread` to return a sentinel non-main thread; call
  `_inc_active_media`; assert `RuntimeError`.

---

## SVC4-14 [LOW] `_track_timer(name=...)` plumbed but no caller passes it

### Problem

`hermes_cli/tui/app.py:1292`. `_track_timer(self, delay, callback, *,
name=None)`. None of the 9 producer call sites pass `name=`. On-unmount
sweep log lines (`Timer N: stop()`) are anonymous.

### Fix

Touch every `_track_timer(` call site to pass a meaningful `name=`:
| Site | Suggested name |
|---|---|
| ~~`bash_service.py:53`~~ | ~~`"bash.watchdog"`~~ — removed per SVC4-8; no `name=` required |
| `lifecycle_hooks.py:262` | `"lifecycle.chevron_clear"` |
| `lifecycle_hooks.py:287` | `"lifecycle.status_error_autoclear"` |
| `app_hooks.py:94` | `"hooks.chevron_clear"` |
| `app_hooks.py:119` | `"hooks.status_error_autoclear"` |
| `theme.py:367` | `"theme.status_error_autoclear"` |
| `context_menu.py:364` | `"context_menu.checking_hint"` |
| `sessions.py:92` | `"session_index.flush"` |
| `feedback.py:156` (after SVC4-1) | `"scheduler.after"` |
| `commands.py:478` (after SVC4-1) | `"commands.revert_sdf"` |
| `commands.py:705` (after SVC4-1) | `"commands.revert_engine"` |

> **Note:** SVC4-8 prescribes removing `bash_service.py:53` entirely; the
> `~~strikethrough~~` row above is retained as a reminder but the watchdog
> call site will not exist post-SVC4-8.

Add ILTIMER-2 sister assertion: every `_track_timer(...)` call site
includes `name=`.

### Tests (1)
- `test_track_timer_name_kwarg_present` — AST scan: every Call to
  `_track_timer` in `services/*.py` and `app.py` has a `keyword(arg="name")`.

---

## SVC4-15 [LOW] `OutputJSONLWriter` `_row_count` increment outside `_rotate_lock`

### Problem

`hermes_cli/tui/headless_session.py:60-82`. `_flush_buf` runs unlocked;
`_fp.writelines` and `self._row_count += len(lines)` race with `_rotate`
(which holds `_rotate_lock` and reopens `_fp`). The `_row_count`
increment is not lock-protected, so rotation can fire twice or skip near
the threshold.

Headless mode is currently single-threaded, but the buffered-output env
flag (`_BUFFERED_OUTPUT`) implies a maintenance trajectory toward
concurrent writes.

### Fix

Either:
1. Document the single-thread contract in the class docstring AND
   add an `assert threading.current_thread() is <fixed-writer-thread>`
   (or no assert, just doc).
2. Move `_row_count` increment and write under `_rotate_lock`.

Prescribed: option 2 — surgical. The lock is acquired briefly during
write; rotation already takes it; no recursive lock concern.

```python
def write(self, payload: dict) -> None:
    line = json.dumps(payload) + "\n"
    ...
    else:
        with self._rotate_lock:
            try:
                self._fp.write(line)
                self._row_count += 1
                if self._row_count > self._MAX_ROWS:
                    self._rotate_locked()   # rename _rotate to _rotate_locked; do not re-acquire
            except OSError:
                logger.warning("HeadlessSession: failed to write output.jsonl", exc_info=True)
```

`_rotate` → `_rotate_locked` (caller holds the lock; remove the inner
`acquire(blocking=False)` check; document).

### Tests (1)
- `test_output_jsonl_threaded_write_consistent` — spawn 2 threads writing
  4000 lines each; assert final row count equals expected post-rotation
  count.

---

## SVC4-16 [LOW] `SessionIndex._thread_lock` is RLock — document the re-entry justification

### Problem

`hermes_cli/tui/session_manager.py:58` uses `threading.RLock` because
`add_session` (L140-147) holds the lock and calls `self.write(...)` which
re-acquires (L74-92). Justified, but a one-line docstring would prevent
the next reviewer from "optimising" it back to `Lock`.

### Fix

Add a comment block above L58:
```python
# SVC4-16: RLock (not Lock) is required because add_session / remove_session
# / update_active take the lock and call self.write() which re-acquires.
# Do not "downgrade" to Lock without unrolling those callers first.
self._thread_lock = threading.RLock()
```

### Tests (0)
Comment-only; no behavioural change.

---

## § Refactor TM-1: `TimerHandle` context-manager / decorator

### Goal

Make `_track_timer` registry self-maintaining. Producers receive a handle
with consistent cancel/auto-deregister semantics; the existing
`_app_timers` registry stays the source of truth for the on-unmount sweep.

### API

New module `hermes_cli/tui/_timer_handle.py`:

```python
"""TimerHandle — auto-deregistering wrapper around Textual app timers.

Replaces ad-hoc `app._track_timer(...)` + `app.set_timer(...)` patterns
in services/* and app.py. Self-deregisters from app._app_timers on
natural fire AND on explicit cancel.

Three factory entry points:
- TimerHandle.one_shot(app, delay, callback, *, name)
- TimerHandle.interval(app, interval, callback, *, name)
- TimerHandle.context(app, delay, callback, *, name) — for `with` form

Thread safety: stop() is called either explicitly (event-loop thread) or
from the _wrapped callback (also event-loop thread, since Textual's
set_timer fires callbacks on the event loop). _app_timers.remove() is
therefore always called from the event-loop thread — no lock required.
Do NOT call stop() from a worker thread without routing through
call_from_thread.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Callable, Iterator


class TimerHandle:
    __slots__ = ("_app", "_timer", "_one_shot", "_stopped")

    def __init__(self, app: Any, timer: Any, *, one_shot: bool) -> None:
        self._app = app
        self._timer = timer
        self._one_shot = one_shot
        self._stopped = False

    @classmethod
    def one_shot(
        cls, app: Any, delay: float, callback: Callable[[], None], *, name: str
    ) -> "TimerHandle":
        holder: list[TimerHandle] = []

        def _wrapped() -> None:
            try:
                callback()
            finally:
                if holder:
                    holder[0].stop()
        timer = app.set_timer(delay, _wrapped, name=name)
        handle = cls(app, timer, one_shot=True)
        holder.append(handle)
        app._app_timers.append(timer)
        return handle

    @classmethod
    def interval(
        cls, app: Any, interval: float, callback: Callable[[], None], *, name: str
    ) -> "TimerHandle":
        timer = app.set_interval(interval, callback, name=name)
        handle = cls(app, timer, one_shot=False)
        app._app_timers.append(timer)
        return handle

    @classmethod
    @contextmanager
    def context(
        cls, app: Any, delay: float, callback: Callable[[], None], *, name: str
    ) -> Iterator["TimerHandle"]:
        handle = cls.one_shot(app, delay, callback, name=name)
        try:
            yield handle
        finally:
            handle.stop()

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            self._timer.stop()
        except Exception:  # il-ex-1-swallow: timer already stopped at teardown
            pass
        try:
            self._app._app_timers.remove(self._timer)
        except (ValueError, AttributeError):
            pass
```

> **Interval lifecycle:** An interval timer remains in `_app_timers` until
> the caller explicitly calls `handle.stop()`. This is intentional — intervals
> are for recurring app-lifetime tasks. The on_unmount sweep will catch any
> un-stopped intervals. Callers that create transient intervals must hold the
> returned handle and call `handle.stop()` when done.

### Migration of BashService watchdog (sample producer)

Before (`services/bash_service.py:53`):
```python
self.app._track_timer(1.5, self._watchdog_running)
```

After (if we keep the watchdog — see SVC4-8 for the "remove it" option):
```python
from hermes_cli.tui._timer_handle import TimerHandle
TimerHandle.one_shot(
    self.app, 1.5, self._watchdog_running, name="bash.watchdog"
)
```

`_track_timer` becomes a thin wrapper around `TimerHandle.one_shot` for
back-compat; ILTIMER-2 enforces direct `TimerHandle` use on new code.

### Migration of `_revert_timers` (commands.py)

Before:
```python
self._revert_timers.append(app.set_timer(10.0, _revert_sdf))
```

After:
```python
self._revert_timers.append(
    TimerHandle.one_shot(app, 10.0, _revert_sdf, name="commands.revert_sdf")
)
```

`CommandsService.teardown()` becomes:
```python
def teardown(self) -> None:
    for h in self._revert_timers:
        h.stop()
    self._revert_timers = []
```

### Migration ordering

Land TM-1 in **two phases**:
1. **Phase A** (this spec, mandatory): introduce `_timer_handle.py`,
   migrate `_track_timer` body to delegate to `TimerHandle.one_shot`.
   No producer changes. All existing call sites work unchanged but now
   self-deregister.
2. **Phase B** (this spec, opportunistic): migrate `AppScheduler.after`
   (SVC4-1), `_revert_timers` (SVC4-1), and `bash watchdog` (SVC4-8) to
   direct `TimerHandle.one_shot` calls with explicit `name=`. Drop the
   `# il-timer-exempt` tags on those sites.

### Tests (4)
- `test_timer_handle_one_shot_deregisters_on_fire`.
- `test_timer_handle_one_shot_deregisters_on_explicit_stop`.
- `test_timer_handle_interval_stays_registered_across_fires`.
- `test_timer_handle_context_manager_stops_on_exit`.

---

## § Invariant gate ILTIMER-2

### Goal

Catch (a) every `set_timer` / `set_interval` call in `services/*.py` and
`app.py` that is NOT wrapped by `TimerHandle` (or the legacy
`_track_timer`), and (b) every `_svc_*` attribute set in
`HermesApp.__init__` / `on_mount` that is NOT in the service teardown
loop registry.

### Patch — `tests/tui/test_invariants.py`

Append a new class `TestILTIMER2Gate`:

```python
class TestILTIMER2Gate:
    """ILTIMER-2 — set_timer/set_interval in app.py and services/*.py must
    be wrapped by TimerHandle (or legacy _track_timer) or carry an
    # il-timer-2-exempt tag. Sister assertion: every _svc_* attribute set
    on HermesApp must be in self._services.
    """

    _SCAN_GLOBS = ("hermes_cli/tui/app.py", "hermes_cli/tui/services/*.py")

    def _scan(self) -> list[str]:
        from pathlib import Path
        import ast
        root = Path(__file__).parent.parent.parent
        violations: list[str] = []
        for pattern in self._SCAN_GLOBS:
            for path in root.glob(pattern):
                rel = path.relative_to(root).as_posix()
                src = path.read_text()
                tree = ast.parse(src)
                lines = src.splitlines()
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    if not isinstance(node.func, ast.Attribute):
                        continue
                    attr = node.func.attr
                    if attr not in {"set_timer", "set_interval"}:
                        continue
                    # Skip if call is inside TimerHandle.one_shot/interval body
                    # (file-level check: tag the helper file).
                    if rel.endswith("_timer_handle.py"):
                        continue
                    # Skip if line carries exemption tag.
                    line_text = lines[node.lineno - 1]
                    if "il-timer-2-exempt" in line_text:
                        continue
                    # Flag all bare set_timer/set_interval calls in the scanned files.
                    # Legitimate call sites (_timer_handle.py and _track_timer body with il-timer-2-exempt)
                    # are excluded above; everything else is a violation.
                    violations.append(
                        f"{rel}:{node.lineno}: bare {attr}() — use TimerHandle or _track_timer"
                    )
        return violations

    def test_no_bare_set_timer_in_app_and_services(self):
        violations = self._scan()
        # The canonical helper site (_track_timer body in app.py) is
        # exempted via inline tag; any other site is a violation.
        assert not violations, (
            "ILTIMER-2: bare set_timer/set_interval in app.py / services:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_services_teardown_coverage(self):
        """Every AppService instance attribute on HermesApp is in self._services."""
        import ast
        from pathlib import Path
        src = (Path(__file__).parent.parent.parent / "hermes_cli/tui/app.py").read_text()
        tree = ast.parse(src)
        # Gate intentionally captures all _svc_* assignments in HermesApp (not just __init__/on_mount)
        # as a safety net — any _svc_* assigned anywhere in the class must be in _services.
        assigned: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "HermesApp":
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Assign):
                        for tgt in sub.targets:
                            if (
                                isinstance(tgt, ast.Attribute)
                                and isinstance(tgt.value, ast.Name)
                                and tgt.value.id == "self"
                                and tgt.attr.startswith("_svc_")
                            ):
                                assigned.add(tgt.attr)
        # Find self._services list literal in __init__ (or appended via .append calls).
        registered: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if (
                        isinstance(tgt, ast.Attribute)
                        and isinstance(tgt.value, ast.Name)
                        and tgt.value.id == "self"
                        and tgt.attr == "_services"
                        and isinstance(node.value, ast.List)
                    ):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                registered.add(elt.value)
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "_services"
            ):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        registered.add(arg.value)
        missing = assigned - registered
        assert not missing, (
            f"ILTIMER-2 sister assertion: _svc_* attrs not in self._services: {sorted(missing)}"
        )
```

After the existing ILTIMER-1 gate (test_invariants.py:4789) keep its
`services/*.py`-only scope; ILTIMER-2 is the wider gate. Co-exist —
ILTIMER-1 forbids un-wrapped `set_timer` in `services/*`, ILTIMER-2
additionally requires `TimerHandle` usage in `app.py` and tags missing
`name=` etc. via the sister assertion.

> **Nested-function scope:** The gate intentionally uses `ast.walk()` to flag ALL `set_timer`/`set_interval` calls in the scanned files, including those in nested functions and closures. This is by design — any bare call anywhere in these files must be wrapped or tagged. If a nested helper legitimately owns a bare call (e.g., inside `TimerHandle._timer_handle.py`), it is excluded by the filename filter. No false positives are expected in the current codebase.

> **Exemption for `_track_timer` body:** The `_track_timer` method in `app.py`
> (after TM-1, it delegates to `TimerHandle.one_shot` which calls `set_timer`
> internally via `_timer_handle.py`) must carry
> `# il-timer-2-exempt: canonical wrap site` on the `set_timer`/`TimerHandle`
> call line. The gate already skips `_timer_handle.py` entirely; the
> `_track_timer` body in `app.py` is NOT in that file, so it must be tagged or
> refactored to not call `set_timer` directly (Phase A: tag it; Phase B: body
> is replaced by `TimerHandle.one_shot(...)`, which moves the bare call into
> `_timer_handle.py`).

### Tests (2 in addition to the gate itself)
- `test_iltimer2_finds_bare_set_timer` — synthesise an offender file in a
  tmp_path, run `_scan`, assert violation listed.
- `test_iltimer2_services_coverage_missing_flagged` — fake `app.py` source
  with `self._svc_foo = ...` and no `self._services` entry; assert
  `test_services_teardown_coverage`-equivalent fails.

> Note: `test_iltimer2_services_coverage_missing_flagged` tests that the gate DETECTS violations (using a synthetic fake-app.py source), not that the production code is violation-free (which `test_services_teardown_coverage` already asserts). These are complementary, not redundant: the gate test runs on real code; the fixture test validates the gate mechanism itself.

---

## § Convergence criteria

A passing implementation must satisfy all five:

1. **SVC4-1..16 each have either a code fix or a documented `il-*-exempt`
   tag** with rationale. Every numbered finding has at least one new test
   in `tests/tui/test_app_services_iv.py`.
2. **TM-1 (`TimerHandle`) lands and `_track_timer` delegates to
   `TimerHandle.one_shot`**. Phase A migration complete; Phase B applied to
   `AppScheduler.after`, `_revert_timers`, and the watchdog (or watchdog
   removed per SVC4-8 prescribed option).
3. **ILTIMER-2 gate added** to `test_invariants.py` and passes on the
   post-fix tree. ILTIMER-1 still passes (no regression in services scope).
4. **Service teardown loop is registry-driven**: `self._services`
   populated in `__init__`; on_unmount iterates that list; new gate
   asserts every `_svc_*` attribute is registered.
5. **Manual smoke (recorded in commit message)**: (a) start TUI, run 200
   bash commands sequentially, exit — assert `len(app._app_timers) == 0`
   at the moment `on_unmount` begins (probe via logging). Instrument by
   adding `_log.info('on_unmount: timer registry has %d entries', len(self._app_timers))`
   at the top of `on_unmount`. Review the log after the smoke run. Remove the
   log line after verification. (b) start a long-running bash command
   (`sleep 30`), `Ctrl+C` Hermes — assert no `sleep` process survives via
   `ps -p $PID` within 2s.

The 4-criterion rule from `feedback_tool_block_done_definition.md` still
applies — "fresh reviewer reports 0 issues" alone is not a stop signal.
Convergence is the 5 bullets above.

---

## § Test plan summary

`tests/tui/test_app_services_iv.py`:

| Section | Tests | Notes |
|---|---|---|
| SVC4-1 | 3 | AppScheduler registered, revert guard, long-duration sweep |
| SVC4-2 | 2 | self-deregister on fire and on exception |
| SVC4-3 | 2 | stop-during-bind, normal teardown |
| SVC4-4 | 4 | counter, retry drain, first-chunk continuation, counter reset per turn |
| SVC4-5 | 2 | cancel-after-popen kills, SIGKILL escalation |
| SVC4-6 | 1 | concurrent writes single timer |
| SVC4-7 | 1 | AST: run_worker receiver is app |
| SVC4-8 | 1 | watchdog removed (or self-deregisters) |
| SVC4-9 | 1 | probe timer daemon=True |
| SVC4-10 | 2 | all services in teardown list; feedback/clipboard/plan called |
| SVC4-11 | 1 | notify workers daemon |
| SVC4-12 | 2 | create_new/reopen orphan killed |
| SVC4-13 | 1 | RuntimeError on worker-thread mutation |
| SVC4-14 | 1 | AST: name= present |
| SVC4-15 | 1 | threaded write consistent |
| SVC4-16 | 0 | comment-only |
| TM-1 | 4 | TimerHandle one_shot/interval/context/explicit stop |
| ILTIMER-2 | 4 | 2 gate test methods + 2 fixture tests (bare set_timer finder; sister gate missing _svc) |

**Total:** ~33 new tests in `test_app_services_iv.py` + 1 gate class
(`TestILTIMER2Gate`, ~4 test methods) in `test_invariants.py`.

> Count breakdown: SVC4-1:3, SVC4-2:2, SVC4-3:2, SVC4-4:4, SVC4-5:2, SVC4-6:1, SVC4-7:1, SVC4-8:1, SVC4-9:1, SVC4-10:2, SVC4-11:1, SVC4-12:2, SVC4-13:1, SVC4-14:1, SVC4-15:1, SVC4-16:0, TM-1:4, ILTIMER-2:4 = 33.

Use the `_FakeThread` pattern (`feedback_bare_thread_closure_testing.md`)
for any `@work(thread=True)` body extraction. Patch `set_timer` /
`set_interval` on a `MagicMock(spec=App)` for handle-registration tests;
patch `time.sleep` with an explicit fake clock for cancel_all escalation.

---

## § Implementation order

**Phase 1 — TM-1 chokepoint (gate dependency):**
1. Land `_timer_handle.py` with `TimerHandle.one_shot/interval/context`.
2. Migrate `_track_timer` body to delegate to `TimerHandle.one_shot`.
   Verify all existing `_track_timer` call sites work unchanged.

**Phase 2 — ILTIMER-2 gate:**
3. Add `TestILTIMER2Gate` to `test_invariants.py`. Run; expect SVC4-1
   (AppScheduler/_revert_timers) and SVC4-14 (missing `name=`) failures
   listed.

**Phase 3 — HIGH producer fixes:**
4. SVC4-1 — migrate `AppScheduler.after` + `_revert_timers` to
   `TimerHandle`, add `_unmounting` guards on revert callbacks.
5. SVC4-2 — covered by §TM-1 Phase A.
6. SVC4-3 — `_NotifyListener._sock` early-assign refactor.
7. SVC4-4 — `_send_flush` longer retry + counter + first-chunk fix.

**Phase 4 — MEDs:**
8. SVC4-5 (PID cancel + SIGKILL), SVC4-6 (write lock), SVC4-7 (comment +
   AST), SVC4-8 (watchdog remove), SVC4-9 (daemon timer), SVC4-10
   (`self._services` registry), SVC4-11 (notify daemon), SVC4-12 (sessions
   orphan kill).

**Phase 5 — LOWs:**
9. SVC4-13 (assert → raise), SVC4-14 (name= sweep), SVC4-15 (rotate lock),
   SVC4-16 (docstring).

---

## § Invariant gates (new + extended)

| Gate | State | Change in this spec |
|---|---|---|
| ILTIMER-1 (`test_invariants.py::TestILTIMER1Gate`) | Unchanged | Still scopes to `services/*.py`; ILTIMER-2 widens to app.py and adds the registry assertion |
| ILTIMER-2 (`test_invariants.py::TestILTIMER2Gate`) | **New** | Wraps set_timer/set_interval in `app.py` + `services/*.py`; sister test for `self._services` completeness |
| (existing) on-unmount service teardown loop | Refactored | Hardcoded tuple → `self._services` list with new-gate coverage |

A future v5 audit re-discovering SVC4-2 (timer leaks) or SVC4-10 (missing
teardown) means a gate regressed and ILTIMER-2 needs tightening before
the producer-side fix can re-land.
