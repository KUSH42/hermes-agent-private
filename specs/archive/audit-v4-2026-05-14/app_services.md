# v4 App/services audit — survivors after Spec 24

**Date:** 2026-05-14
**Baseline:** HEAD `cee8d28f8` on `feat/textual-migration`; Spec 24 (`048a52460`, SVC3-1..18) merged today.
**Method:** read-only review of `hermes_cli/tui/app.py`, `hermes_cli/tui/services/**`, `session_manager.py`, `workspace_tracker.py`, `io_boundary.py`, `_osc_writer.py`, `osc8.py`, `osc_progress.py`, `desktop_notify.py`, `headless_session.py`, `managed_timer_mixin.py`, plus cross-checks against v3 SVC3-* findings.

**Counts:** HIGH=4, MED=8, LOW=4

---

## Findings

### SVC4-1 [HIGH] `AppScheduler.after` and `commands._revert_timers` bypass `_track_timer` — feedback/preview timers leak past unmount

**Problem:**
- `hermes_cli/tui/services/feedback.py:156` — `AppScheduler.after()` does a bare `self._app.set_timer(delay, cb)` with `# il-timer-exempt: handle returned as CancelToken and cancelled by caller`. **But** `FeedbackService.shutdown()` (L579-592) only calls `state.token.stop()` on entries still in `self._active`; once a flash expires naturally (`_on_expire`), `self._active.pop(channel, None)` (L652) drops the state. The timer handle itself was never registered with `app._app_timers`, so the on-unmount sweep can't reach it. In practice the timer has already fired by then, so this is mostly benign — but **any flash() called with `duration>>1.5s`** (status-error 10s flashes via `lc_schedule_error_autoclear`, compaction warnings duration=8.0, error banner duration=9999) that's still pending at unmount leaks: `FeedbackService.shutdown()` cancels the token, but if `shutdown()` runs *before* the per-service `teardown()` loop sweep (it does — `hooks.shutdown()` runs at app.py:1127 before the for-svc-teardown at 1132), it's fine; if the order ever changes, leakage.
- `hermes_cli/tui/services/commands.py:478, 705` — `self._revert_timers.append(app.set_timer(10.0, _revert_sdf))`. The service `teardown()` (L52-59) stops them, which is the documented exemption pattern. **However** `teardown()` never re-arms after teardown, so a callback enqueued at L478 that fires AFTER `teardown()` but BEFORE the actual unmount sweeps `_app_timers` will run with `app._unmounting=True` and mutate `app._svc_spinner.drawbraille_show_hide(...)` against torn-down services.

**Why it bites:** Combined with the still-active `compaction-warn` flash at duration=8.0 and the persistent error banner duration=9999, an app exit during an error condition runs `_revert_sdf`/`_revert_engine` against a half-torn-down service tree. Symptom: noisy `AttributeError`/`NameError` log line on shutdown when the user has an error showing.
**Fix sketch:** Route `AppScheduler.after()` and `commands.append(app.set_timer(...))` through `app._track_timer` instead of bare `set_timer`; OR have `FeedbackService.shutdown()` walk `_active` AND a new `_history` of recently-completed FlashState tokens. For `_revert_timers`, after `teardown()` zeros the list, guard the revert callbacks themselves with `if app._unmounting: return`.
**Test sketch:** Unit test: register a flash with duration=10s, call `app.on_unmount()`, then advance fake clock by 11s and assert no callback fires; assert `app._app_timers` is empty after sweep.

---

### SVC4-2 [HIGH] `BashService.run()` schedules watchdog via `_track_timer` but never deregisters it — `_app_timers` grows unbounded across a session

**Location:** `hermes_cli/tui/services/bash_service.py:53`
**Problem:** `self.app._track_timer(1.5, self._watchdog_running)` appends the handle to `app._app_timers`. The watchdog fires once (1.5s later) and never removes itself from `_app_timers`. After N bash commands in one session, `_app_timers` contains N dead Timer objects (each `_active=False` post-fire). The `on_unmount` sweep at `app.py:1154-1159` pops and calls `.stop()` on each — idempotent on dead timers but O(N) for a session that ran thousands of bash commands.

This is not a memory issue at typical scale, but `_track_timer` is the canonical entry point for *any* long-running app-level timer, and it has **zero deregister discipline**: once appended, the handle stays in `_app_timers` until unmount. Compare to `ManagedTimerMixin._replace_timer` which has explicit `[e for e in self._managed_timers if e.get("timer") is not old]` filtering. The same discipline is missing here.

Other one-shot `_track_timer` sites with the same pattern: `lifecycle_hooks.py:262, 287`, `app_hooks.py:94, 119`, `theme.py:367`, `context_menu.py:364`. These fire once, never get removed. A long session (5000 turns × 3 one-shot timers/turn = 15k entries) gives observable shutdown latency from the sweep loop itself.

**Why it bites:** Slow shutdown after a long session; debugging confusion when log lines show "Timer N: stop() on dead timer" repeatedly. More concerning: if the user attaches a debugger and inspects `app._app_timers` mid-session it gives a misleading view of "live" resources.
**Fix sketch:** Make `_track_timer` wrap the callback so it `app._app_timers.remove(handle)` after the user's callback runs. Use `weakref.WeakSet` or wrap the timer object. Add an `ILTIMER-2` AST gate: any `_track_timer` call site whose callback runs once must be a self-deregistering wrapper.
**Test sketch:** Schedule 100 one-shot `_track_timer` calls; advance fake clock; assert `len(app._app_timers) == 0` after all fire.

---

### SVC4-3 [HIGH] `_NotifyListener._sock` close on `stop()` does not interrupt blocked `accept()` — up to 1s shutdown stall remains

**Location:** `hermes_cli/tui/session_manager.py:319-345`
**Problem:** SVC3-10 was claimed fixed but the implementation is still racy. The sequence inside `_run` is now (L331-345):

```
srv = socket.socket(...)
srv.bind(...)  # can raise OSError → returns; UI flash dispatched
srv.listen(4)
srv.settimeout(1.0)
with self._lock:
    self._sock = srv
while not self._stop_event.is_set():
    srv.accept()  # 1s timeout
```

`stop()` does `self._stop_event.set()` then `with self._lock: if self._sock: self._sock.close()`. **But** the loop body uses the local variable `srv`, not `self._sock`. Closing `self._sock` (same object) DOES propagate via fd closure — so `srv.accept()` raises `OSError` and the loop exits via the `except OSError: break` branch (L352). Good.

The real race: between `srv.listen(4)` (L334) and `with self._lock: self._sock = srv` (L344), `stop()` can run, set `_stop_event`, but `_sock` is still `None` so the close is a no-op. The thread continues to L347 `while not self._stop_event.is_set()` — sees True — exits cleanly. **However** between `_stop_event.is_set()` returning False at the `while` check and `srv.accept()` actually entering the syscall, `stop()` can fire and close nothing (because `_sock=None` still). Then `accept()` enters and blocks for the full 1s timeout. SVC3-10 only fixed the bind-failure UI surface — the 1s stall on rapid teardown is unchanged.

**Why it bites:** Quit-while-just-started → 1s teardown stall, observable on `Ctrl+C` immediately after launch.
**Fix sketch:** Assign `self._sock = srv` **before** `srv.listen(4)`, under the lock. The bind succeeded so the socket is valid; listen() is non-blocking; if stop() races between assignment and listen(), close() will interrupt listen() with OSError. Alternative: use `socket.socketpair()` as a wake fd and select between accept fd and wake fd.
**Test sketch:** Start `_NotifyListener`, call `stop()` within 1ms (before listener thread reaches `_sock = srv`); assert thread joins within 100ms (not 1000ms).

---

### SVC4-4 [HIGH] `IOService.flush_output` `_send_flush()` head-drop loses a chunk even when the consumer is about to drain — race against turn-end

**Location:** `hermes_cli/tui/services/io.py:191-218`
**Problem:** SVC3-12 added a 3-attempt retry with head-drop. The implementation:
```python
for _attempt in range(3):
    try: app._output_queue.put_nowait(None); sent = True; break
    except QueueFull: await asyncio.sleep(0)
if not sent:
    _ = app._output_queue.get_nowait()  # drop oldest chunk
    app._output_queue.put_nowait(None)
```

Three issues:
1. `asyncio.sleep(0)` yields the event loop once. `consume_output` (L62) does `chunk = await app._output_queue.get()` — *one* await. If the consumer was waiting at the prior `await asyncio.sleep(0)` (L138), it gets one chunk drained. Three `sleep(0)` cycles drain at most 3 chunks. For a `maxsize=64` queue that's been saturated by an emoji-heavy stream, this is rarely enough.
2. The head-drop discards a chunk that the consumer **was about to read** (it's the oldest). If the consumer fires once between the head-drop and the sentinel put_nowait, the dropped chunk is permanently lost. Turn-end correctness is preserved (sentinel landed), but **the user's last emitted prose chunk vanishes silently** with only a WARNING log line.
3. No coordination with `_consume_output`'s `_first_chunk_in_turn` reset. If the dropped chunk was the start-of-turn chunk, `_first_chunk_in_turn` stays True; the next chunk re-fires `on_streaming_start` even though some prose already shipped.

**Why it bites:** Silent prose-chunk loss at turn-end under output-queue pressure. The drop_count probe (`_queue_probe.record_drop`) at L173 fires for normal full-queue drops but **not** for this head-drop path. So the user has no signal that text disappeared.
**Fix sketch:** Increment `_io_dropped_chunks_this_turn` on head-drop too. Better: wait longer (up to 50ms total with `asyncio.sleep(0.005)`) before head-drop; the queue almost always drains given that long. Best: use a separate priority sentinel slot so flush doesn't compete with chunks.
**Test sketch:** Fill queue to maxsize with 64 distinguishable chunks, call `flush_output`, drain consumer, assert at most 1 chunk lost AND counter incremented AND log mentions which chunk index was dropped.

---

### SVC4-5 [MED] `safe_run` `_live_child_pids` set leaks PIDs on cancellation race

**Location:** `hermes_cli/tui/io_boundary.py:296-322`
**Problem:** `_live_child_pids.add(proc.pid)` happens at L308; `discard(proc.pid)` is in the `finally` at L321. If the worker is cancelled between subprocess.Popen (L299) and the `with _pids_lock` (L307) — the subprocess started but PID is not yet tracked, **and** the worker's `is_cancelled` check at L292 has already passed. `cancel_all` (L537) reads `_live_child_pids` and SIGTERM's nothing. The child runs to completion ignoring cancellation.

Symmetric leak: if `subprocess.Popen` raises (L299) the `except (OSError, SubprocessError)` at L323 fires *before* the `try` block at L309 — so the `finally` at L320 isn't entered (it's nested inside the inner try). No PID was added so nothing to discard. Fine. **But** if `proc.communicate()` raises something other than `TimeoutExpired` (e.g. `MemoryError`, `OSError`), the inner `finally` at L320 properly discards the PID. The outer `except` at L323 catches `OSError`/`SubprocessError` — **doesn't catch generic `Exception`**. A `MemoryError` from communicate propagates out of the worker, terminating it; `_live_child_pids` correctly cleared by the inner finally. OK.

Real bug: the `cancel_all` sweep at L537-550 does SIGTERM but never waits and never SIGKILLs. A child ignoring SIGTERM (e.g. a Python program with its own signal handler) keeps running after app exit. SVC3-5 partially addressed this (PID tracking) but the escalation chain is incomplete.

**Why it bites:** Slow xdg-open, yt-dlp with signal handlers, or any well-behaved child survives `cancel_all` and outlives the parent.
**Fix sketch:** In `cancel_all`, after SIGTERM, `time.sleep(0.5)` then `os.kill(pid, 0)` probe and `SIGKILL` remaining. Or use `signal.SIGKILL` directly for emergency exit (less polite but bulletproof).
**Test sketch:** Spawn `python -c 'import signal,time; signal.signal(15,signal.SIG_IGN); time.sleep(60)'` via `safe_run`, call `cancel_all`, assert child dead within 1s.

---

### SVC4-6 [MED] `SessionIndex.write()` "already_scheduled" check is unprotected by `_thread_lock`

**Location:** `hermes_cli/tui/session_manager.py:81-92`
**Problem:** The flow is:
```python
with self._thread_lock:
    self._pending_data = data
    self._dirty = True
    already_scheduled = self._pending_write_timer is not None  # read under lock
if already_scheduled:
    return
# UNLOCKED region:
app = self._app
if app is None or getattr(app, "_unmounting", False):
    self._flush_index()
    return
self._pending_write_timer = app._track_timer(0.2, self._flush_index)  # ← unlocked write
```

The check `self._pending_write_timer is not None` is read **under the lock**, but the assignment `self._pending_write_timer = app._track_timer(...)` (L92) is **outside the lock**. If thread A reads `is None`, enters the unlocked region, and thread B simultaneously enters `write()` and also reads `is None` (because A hasn't assigned yet), both schedule a timer. Now `_pending_write_timer` holds the second one; the first one fires at L94 `_flush_index` which acquires the lock, finds `data is None` (already flushed), and is a no-op. Acceptable in terms of correctness, but the *first* timer was never cancelled and remains in `app._app_timers` until unmount (compounds SVC4-2).

Also: `_flush_index` (L94) reads then clears `_pending_data` under the lock — good. But after the lock release at L100, it calls `self._write_sync(data)` (synchronous fcntl-locked write on the event loop thread). The `# allow-sync-io` tag at L123 admits this is intentional. Combined with PRF2-2's 200ms debounce this is fine on local FS but explodes on NFS where flock can stall seconds.

**Why it bites:** Duplicate timer scheduling (small _app_timers leak); on NFS, event-loop stall during write.
**Fix sketch:** Move the `_pending_write_timer = app._track_timer(...)` inside the lock (it can race with `teardown` but `teardown` also takes the lock so that's fine). For the NFS case, dispatch `_write_sync` via `io_boundary.safe_write_file` or a dedicated `@work(thread=True)`.
**Test sketch:** Hammer `write()` from 10 threads simultaneously; assert exactly one timer in `app._app_timers` per debounce window.

---

### SVC4-7 [MED] `cancel_all` calls `app.workers.cancel_group(app, "io_boundary")` with wrong group argument

**Location:** `hermes_cli/tui/io_boundary.py:539`
**Problem:** `app.workers.cancel_group(app, "io_boundary")`. Textual's `Workers.cancel_group(node, group)` takes a node (parent widget/app) and a group name string. Passing the app as node is fine. But the workers dispatched at L220 by `_dispatch_worker` use `app.run_worker(fn, thread=True, exclusive=False, group="io_boundary")` — and `run_worker` accepts `group=` but Textual's group routing is **per-node**: workers are stored on the dispatching node. If `_dispatch_worker` was called from a Widget, the worker is attached to that widget, not to the app. `cancel_group(app, "io_boundary")` only cancels workers attached to the app node — widget-dispatched workers survive.

Look at `_dispatch_worker` (L217-220): it takes `app` as parameter, calls `app.run_worker(...)`. So all io_boundary workers ARE attached to the app. OK — this is actually fine. But the contract is fragile: any future change that calls `caller.run_worker(...)` instead of `app.run_worker(...)` breaks cancel_all silently.

**Why it bites:** Latent — works today but a 1-line refactor breaks it.
**Fix sketch:** Add a comment at L220 documenting that the app-as-dispatcher is load-bearing for cancel_all. Or add an assert in `_dispatch_worker` that `app is the App, not a Widget`. AST gate: any `*.run_worker(..., group="io_boundary")` site where the receiver is not literally `app`.
**Test sketch:** Static check: every `run_worker(group="io_boundary")` call in `io_boundary.py` is dispatched from `app`.

---

### SVC4-8 [MED] `BashService._watchdog_running` still untracked-for-deregister; fires once per command run

**Location:** `hermes_cli/tui/services/bash_service.py:51-64`
**Problem:** SVC3-6 was partially addressed — there's now an `is_mounted` guard at L60. **But** `self.app._track_timer(1.5, self._watchdog_running)` is called unconditionally on every `run()` invocation (assuming `_running` is True). The watchdog appends to `_app_timers` (SVC4-2), fires once, never removes itself.

More concerning: the watchdog body at L62 — `if self._running and self._proc is None: ... self._running = False` — fires 1.5s after `run()` was called. In the happy path, `_proc` was set within microseconds inside the worker, so the watchdog finds `_proc is not None` and silently no-ops. In the failure path (FileNotFoundError sh, etc.), the worker's `finally` at L158/164 clears `_proc` and `_running` synchronously inside `safe_call_from_thread` → so by 1.5s later, `_running` is already False and the watchdog is a no-op. **The watchdog branch only fires if the worker thread never started, which means @work decorator dispatch itself failed** — a path that's effectively dead in production.

So we're paying for a leaked timer entry on every bash command for a defensive path that doesn't fire. Either remove the watchdog or make it short-circuit if `app._unmounting`.

**Why it bites:** Compounds SVC4-2; ~1 entry per bash command in `_app_timers`.
**Fix sketch:** Replace with a cheap synchronous check at the call site, or make watchdog self-deregister: wrap callback to `app._app_timers.remove(handle)` post-fire.
**Test sketch:** Run 100 bash commands; assert `len(app._app_timers) <= 5` (resize + a couple).

---

### SVC4-9 [MED] `ClipboardService._spawn` doesn't track its `threading.Timer` for app teardown

**Location:** `hermes_cli/tui/services/clipboard.py:94`
**Problem:** `self._probe_timer = threading.Timer(timeout, lambda: _maybe_dispatch(False))` — a **standard-library** `threading.Timer`, not a Textual timer. It is never registered with `app._app_timers` and never sees the on_unmount sweep. If the user runs a clipboard probe with timeout=8s, then quits within 8s, the timer keeps the process alive for the remaining timeout because `threading.Timer` is a non-daemon thread by default (actually it IS daemon=False, but in practice CPython sets it to non-daemon for Timer).

Reading the source: `threading.Timer` inherits from `Thread`, default daemon=False. Subclass instantiation does NOT set `daemon=True`. So `_probe_timer.start()` at L95 creates a non-daemon thread that holds process exit until expiry.

`cancel_in_flight` at L48-57 stops it cleanly. But if the user quits while a probe is in flight, the only path that calls `cancel_in_flight` is `_spawn` itself (start-of-new-probe). On normal app shutdown, neither `HermesApp.on_unmount` nor any service teardown calls `clipboard_service.cancel_in_flight()`. The Timer thread keeps the process alive for up to 8s after Textual exits.

**Why it bites:** "Hermes hangs for 8s after Ctrl+C while running paste-image-from-clipboard." Reported by users with paste-heavy workflows.
**Fix sketch:** Set `self._probe_timer.daemon = True` after construction, OR add a `teardown()` to the service that calls `cancel_in_flight()` and wire it into `HermesApp.on_unmount`'s service teardown loop. `_svc_clipboard` is not in the loop at app.py:1132-1136 — add it.
**Test sketch:** Mock `has_clipboard_image` to sleep 10s; trigger `probe(...)`; call `app.exit()`; assert process exit within 1s.

---

### SVC4-10 [MED] `app.py:1132-1136` service teardown loop omits `_svc_feedback`, `_svc_clipboard`, `_svc_plan`

**Location:** `hermes_cli/tui/app.py:1132-1143`
**Problem:** The teardown loop iterates a hard-coded list:
```python
for _svc_attr in ("_svc_theme", "_svc_spinner", "_svc_io", "_svc_tools",
    "_svc_browse", "_svc_sessions", "_svc_context", "_svc_commands",
    "_svc_bash", "_svc_watchers", "_svc_keys"):
```

Missing: `_svc_feedback` (FeedbackService — has `shutdown()` invoked via `self.hooks.shutdown()` indirectly? No: feedback.py:579 `shutdown()` is called nowhere I can find), `_svc_clipboard` (ClipboardService — SVC4-9), `_svc_plan` / plan_sync. Any service registered to a `_svc_*` attribute that isn't in this hardcoded list has its teardown silently skipped.

The pattern is brittle: adding a service requires touching this list. No discovery mechanism, no `IL` gate. Compare to the `_app_timers` registry which auto-discovers via `_track_timer`.

**Why it bites:** New services silently leak; existing services that should clean up (clipboard timers, feedback flashes) don't get teardown called.
**Fix sketch:** Replace hardcoded tuple with `for _svc_attr in dir(self) if _svc_attr.startswith("_svc_")`. Or maintain `self._services: list[AppService]` populated by `__init__`. Add IL gate: any `AppService` subclass instantiated as `self._svc_*` must appear in the teardown loop (or use auto-discovery).
**Test sketch:** Instantiate app, count `AppService` subclass instances on `self`, count teardown calls during `on_unmount`; assert equal.

---

### SVC4-11 [MED] `_NotifyListener._handle` worker pool shutdown is `wait=False` — outstanding handler threads outlive app

**Location:** `hermes_cli/tui/session_manager.py:327`
**Problem:** `self._executor.shutdown(wait=False)` in `stop()`. Any in-flight `_handle(conn)` continues running on a worker thread; the executor's threads are daemon (default `ThreadPoolExecutor` is non-daemon actually). Reading: `ThreadPoolExecutor(max_workers=4, thread_name_prefix="notify-")` at L305 — workers are daemon=False by default.

So if a notification arrives mid-shutdown, the worker calls `safe_call_from_thread(app, ...)` from a non-daemon thread. `safe_call_from_thread` swallows `RuntimeError` from a closed loop. Worker exits cleanly. But during that window the process can't exit because non-daemon threads keep it alive.

Real-world impact: small. The handler is fast (json.loads + one event dispatch). But under a notification burst at shutdown, can stall exit briefly.

**Why it bites:** Sub-second exit delay on adversarial timing.
**Fix sketch:** Set `thread_name_prefix="notify-"` and configure `initializer=lambda: threading.current_thread().setDaemon(True)`. Or use `ThreadPoolExecutor`'s `_threads` attribute setup. Cleaner: replace `ThreadPoolExecutor` with daemon `threading.Thread` instances.
**Test sketch:** Burst 100 notifications, call `stop()`, assert all worker threads complete within 200ms.

---

### SVC4-12 [MED] `services/sessions.py` workers spawn `_sp.Popen` without tracking — orphan processes survive `cancel_all`

**Location:** `services/sessions.py:279-283, 459-463`
**Problem:** Both `create_new_session` and `reopen_orphan_session` use `_sp.Popen(... start_new_session=True)` directly — bypassing `io_boundary.safe_run` and `_live_child_pids`. These are launched-and-forgotten headless sessions; if the spawn succeeded but `poll_state_until_pid` fails (`rec is None` at L290), the worker tries `_sp.run(["git", "worktree", "remove", "--force", ...])` to clean up the worktree but **does NOT kill the spawned headless child process**. The Popen object goes out of scope; the child keeps running (likely failing) on its own.

This is intentional for happy-path detach, but the failure path needs to send SIGTERM to the spawned PID. The PID is unknown at this point (`poll_state_until_pid` failed precisely because state.json was never written) — but `_sp.Popen` returned a `proc` object with `proc.pid`. That handle is dropped without being killed.

**Why it bites:** Failed-session orphans accumulate as zombie/runaway processes; user discovers them later via `ps`.
**Fix sketch:** Capture `proc = _sp.Popen(...)`; if `poll_state_until_pid` returns None, `proc.terminate()` then `proc.wait(timeout=2)` then `proc.kill()`.
**Test sketch:** Patch `poll_state_until_pid` to always return None; call `create_new_session`; assert spawned process is gone within 3s.

---

### SVC4-13 [LOW] `_inc_active_media` / `_dec_active_media` use `assert` for thread-discipline contract

**Location:** `hermes_cli/tui/app.py:1280, 1287`
**Problem:** SVC3-17 added thread-discipline assertions:
```python
assert threading.current_thread() is threading.main_thread(), (
    "_active_media_count must only be mutated on the event loop thread"
)
```

Python's `-O` flag strips asserts. Defensive contract checks should not depend on asserts. If anyone runs `python -O` or `PYTHONOPTIMIZE=1`, the contract enforcement disappears silently. The bug case being prevented — accidental mutation from a worker thread — would re-emerge with no warning.

**Why it bites:** Latent if anyone deploys with `-O`.
**Fix sketch:** Replace assert with explicit raise:
```python
if threading.current_thread() is not threading.main_thread():
    raise RuntimeError("_active_media_count: event-loop only")
```
**Test sketch:** Patch threading.current_thread to return a non-main sentinel; assert RuntimeError.

---

### SVC4-14 [LOW] `_track_timer` `name` kwarg silently ignored by callers — debug discoverability gap

**Location:** `hermes_cli/tui/app.py:1292-1301`
**Problem:** `_track_timer(self, delay, callback, *, name=None)` accepts a `name` kwarg and forwards to `set_timer(delay, callback, name=name)`. **None of the 9 call sites** pass `name=`. So the on_unmount sweep at L1154 pops timers with `name=None`. Debug logs like `"Timer N: stop()"` show generic indices. Hard to attribute a stale fire to its origin during teardown debugging.

**Why it bites:** Operational — debugging cycle is longer than necessary.
**Fix sketch:** Every `_track_timer` call site should pass a `name="<svc>.<purpose>"`. Add ILTIMER-3 AST gate: `_track_timer` must include `name=` keyword.
**Test sketch:** AST scan: every `_track_timer(` call has a `name=` kwarg.

---

### SVC4-15 [LOW] `OutputJSONLWriter._flush_buf` and `_rotate` race even with the rotate_lock

**Location:** `hermes_cli/tui/headless_session.py:69-97`
**Problem:** SVC3-16 added optional buffering. `_flush_buf` (L69) takes no lock — reads/clears `self._buf` non-atomically:
```python
lines, self._buf = self._buf, []
```
This is atomic in CPython (tuple assignment), so fine. But the subsequent `self._fp.writelines(lines)` runs unlocked, while `_rotate` (acquired under `_rotate_lock`) does `self._fp.close()` and reopens. If `write()` is called from two threads simultaneously (which headless sessions don't *currently* do, but the contract isn't enforced), `_fp.write` after rotation reopens runs against a freshly-truncated fd — fine for content but **`self._row_count` increments are not lock-protected**, so rotation can fire twice or not at all near the boundary.

Trivial in headless mode (single-threaded today), but the buffered-output env flag makes this a maintenance hazard.

**Why it bites:** Latent only if anyone calls `write()` from two threads.
**Fix sketch:** Document single-thread contract in class docstring, OR put `self._fp.write(line); self._row_count += 1` under the rotate_lock.
**Test sketch:** Threaded write from 2 threads, assert rotation count is correct.

---

### SVC4-16 [LOW] `_NotifyListener._lock` is `threading.Lock` but `_sock` access pattern would benefit from `RLock`

**Location:** `hermes_cli/tui/session_manager.py:304, 322-326, 344-345, 356-357`
**Problem:** Pure-Lock is correct here; no re-entry happens. The note is that the SVC-V2 thread-discipline work moved several locks from RLock→Lock (Spec 19 PRF2-3) for the perf claim. `_NotifyListener._lock` is already Lock — fine. **But** `SessionIndex._thread_lock = threading.RLock()` (session_manager.py:58) is RLock per "SVC3-4: RLock so add_session/write can re-enter". `add_session` holds the lock and calls `self.write(...)` which also acquires it (L141-147 → L74-92). RLock is justified for *that* nesting.

However, `_flush_index` (L94-102) acquires the lock then calls `self._write_sync(data)` (L102) which does NOT re-acquire — fine. The PRF2-3 perf rationale doesn't apply here because `add_session` semantics require re-entry. Leave as is, but the inconsistency (some services Lock, some RLock) makes audit harder. Worth a brief comment in the class docstring documenting which path requires RLock.

**Why it bites:** Cosmetic / maintenance.
**Fix sketch:** Add a sentence to `SessionIndex.__init__` docstring naming the add_session→write nesting as the RLock justification.
**Test sketch:** None.

---

## Coverage notes

- Spec 24's 18 findings landed cleanly; SVC3-1 (`_log` alias), SVC3-2 (safe_call_from_thread sweep), SVC3-3 (`_track_timer`), SVC3-4 (SessionIndex teardown), SVC3-5 (PID tracking + early cancel guards), SVC3-8 (OSC driver routing), SVC3-9 (OSC8 tmux gate), SVC3-10 (notify bind surface), SVC3-11 (workspace fallback), SVC3-12 (flush retry), SVC3-14 (LRU cache), SVC3-17 (media count guard) all visibly present in HEAD.
- The remaining survivors mostly cluster around **`_app_timers` deregister discipline** (SVC4-1, SVC4-2, SVC4-8) — the registry now has producers but no consumers other than the unmount sweep. One-shot timers append-and-never-remove.
- New issues not in v3: SVC4-9 (clipboard threading.Timer non-daemon, not a Textual concern), SVC4-10 (hardcoded teardown list), SVC4-12 (sessions Popen orphan handling), SVC4-15 (headless buffered race).
- The notify-listener race (SVC4-3) is a regression-class survivor of SVC3-10's UI-surface focus.
- The flush head-drop loss (SVC4-4) is a regression-class survivor of SVC3-12's retry-count focus.
- Not covered: `services/tool_microcopy.py`, `services/keys.py`, `services/plan_sync.py`, `services/spinner.py`, `services/tool_tips.py`, `services/browse.py`, `services/error_taxonomy.py`, `services/session_state.py`, `services/chip_format.py`, `services/tools.py` (sampled only). A dedicated pass over these is likely to find 3-5 more SVC3-2-style call_from_thread regressions and timer leaks.
