# AUD4-AL — App lifecycle audit (HEAD fc7975c38)

Scope: `app.py`, `services/lifecycle_hooks.py`, `pane_manager.py`,
`session_manager.py`, `session_widgets.py`, `services/sessions.py`,
`services/io.py` (lifecycle ties), `services/watchers.py`, `headless_session.py`,
`state.py`, `app_constants.py`, `app_utils.py`, `_timer_handle.py`.

Verified against working tree at HEAD `fc7975c38`. AUD3-AL closures
(H-AL-1..3, M-AL-1..N, L-AL-1..N) not re-raised.

---

## HIGH (3 issues)

### H-AL-1: IOService.write_output drop accounting is dead code
- **Location:** `hermes_cli/tui/services/io.py:192-219`
- **Problem:** `write_output()` schedules `app._output_queue.put_nowait` via
  `app._event_loop.call_soon_threadsafe(app._output_queue.put_nowait, text)`
  (line 195). `call_soon_threadsafe` schedules the call to run *later* on the
  event loop and returns immediately — any `asyncio.QueueFull` raised by
  `put_nowait` is raised inside the event loop, not in the calling worker
  thread. The `except asyncio.QueueFull` block at line 206 (which records the
  drop, sets `status_output_dropped`, increments `_io_dropped_chunks_this_turn`)
  is therefore unreachable. Dropped chunks during the worker→loop submission
  path are never accounted for; the user-facing "Output dropped" status flag
  is never raised; `_io_dropped_chunks_this_turn` stays at 0, so
  `lc_clear_output_dropped` never logs the warning either.
- **Fix:** Either submit via a wrapped coroutine that catches `QueueFull` and
  routes back through `safe_call_from_thread`, or replace the
  `call_soon_threadsafe(put_nowait, …)` pattern with a synchronous
  `asyncio.run_coroutine_threadsafe(_put_or_drop(...), loop)` whose body does
  the `put_nowait` + `except QueueFull` accounting on the loop. The
  `flush_output` path at lines 227-260 already shows the correct pattern
  (run_coroutine_threadsafe with retry/head-drop on the loop).
- **Test:** Fill `_output_queue` to maxsize, call `write_output` from a worker
  thread, run one iteration of the event loop, assert
  `app._io_dropped_chunks_this_turn > 0` and `app.status_output_dropped is True`.

### H-AL-2: HeadlessSession never closes its OutputJSONLWriter
- **Location:** `hermes_cli/tui/headless_session.py:157-205`
- **Problem:** `HeadlessSession.run()` calls `self._cli.run()` inside a
  `try / finally: self._on_complete()`. `_on_complete` only sends an IPC
  notification — it never calls `self._writer.close()`. When
  `HERMES_HEADLESS_BUFFERED_OUTPUT=1`, `OutputJSONLWriter._buf` only flushes
  via `close()` or when the line-count / interval thresholds trigger; on
  normal shutdown the trailing buffered lines (anything below `_FLUSH_LINES=64`
  or younger than `_FLUSH_INTERVAL_S=0.5s`) are silently dropped. The open
  file descriptor is closed by Python's interpreter shutdown via `__del__`
  but its `_buf` is not flushed first because there is no `__del__`.
- **Fix:** Add `self._writer.close()` in `HeadlessSession._on_complete()`
  before the IPC notification (or in a separate finally inside `run()`).
- **Test:** Set `HERMES_HEADLESS_BUFFERED_OUTPUT=1`, instantiate a
  `HeadlessSession` with a writer that holds 5 buffered lines, call `run()`
  with a no-op cli, then read the on-disk `output.jsonl` and assert all 5
  lines are present.

### H-AL-3: _SessionNotification queue is unbounded across rapid pushes
- **Location:** `hermes_cli/tui/session_widgets.py:296-332`
- **Problem:** `_SessionNotification._queue: list[dict]` is appended in
  `push()` (line 306) on every notification dispatched from
  `_NotifyListener._handle` via `SessionsService._on_session_notify_event` →
  `handle_session_event`. Each batch from a remote session is capped at 100
  by `_NotifyListener` (`_NOTIFY_BATCH_CAP`), but successive batches stack
  into `_queue` without an upper bound. The widget drains one event every
  ~5 s (`_auto_dismiss` timer). A burst of sessions firing IPC notifications
  (e.g. 10 background workers completing simultaneously every minute) can
  grow `_queue` indefinitely while the widget is `--visible`.
- **Fix:** Cap `_queue` size (e.g. 50) in `push()` — drop oldest when full —
  or drop the new event when full (whichever matches UX intent; the existing
  100-cap log on the listener side suggests "drop new" is consistent).
- **Test:** Call `push()` 200 times in a row without advancing the 5 s
  timer; assert `len(_queue) <= cap` and that no event is lost from the
  *most recent* 50.

---

## MED (6 issues)

### M-AL-1: SessionBar._rebuild double-mount race via call_after_refresh
- **Location:** `hermes_cli/tui/session_widgets.py:72-105`
- **Problem:** `_rebuild()` removes existing children synchronously (line 101)
  then schedules `inner.mount(*_w)` via `call_after_refresh` (line 105).
  Two consecutive calls within one event-loop tick (e.g. `update_sessions`
  fires twice from `poll_session_index` + `refresh_session_records_from_index`
  during a session-create burst) both pass the empty-children check, both
  schedule mounts, and after the next refresh both lambdas execute. The
  second rebuild's `for child in list(inner.children): child.remove()`
  does *not* see the first lambda's not-yet-mounted widgets, so both
  callbacks mount their full button set — producing duplicate session
  buttons.
- **Fix:** Cancel any pending mount before scheduling a new one (store
  the `call_after_refresh` handle / a generation counter on the widget;
  the lambda compares the counter on fire and no-ops if stale).
- **Test:** Call `update_sessions(records_a)` then `update_sessions(records_b)`
  in the same tick, run one refresh, assert
  `len(inner.children) == len(records_b) + 1` (records + add-btn).

### M-AL-2: _register_lifecycle_hooks is non-idempotent (no remount guard)
- **Location:** `hermes_cli/tui/app.py:1812-1827`, `services/lifecycle_hooks.py:188-192`
- **Problem:** `on_unmount` calls `hooks.shutdown()` (via
  `LifecycleService.teardown`), which clears `_registrations`. `_unmounting`
  and `_lifecycle_hooks_wired` are left True. Re-mounting the same app
  (Textual permits this in tests and remount workflows) calls
  `on_mount` → `_register_lifecycle_hooks` → iterates registry and re-fires
  `wire_hooks` on each service, then re-registers `on_streaming_start` /
  `on_streaming_end` (lines 1824-1825). The registry was cleared by
  `shutdown`, so first remount works. But `_lifecycle_hooks_wired` is still
  True from the prior mount — there is no reset in `on_unmount`. Any later
  `register_service` call during shutdown teardown or a remount would
  short-circuit and skip wiring on the new hooks instance.
- **Fix:** Reset `self._lifecycle_hooks_wired = False` in `on_unmount` (next
  to `self._unmounting = True`) and reset `self._unmounting = False` at the
  top of `on_mount`. Or guard `_register_lifecycle_hooks` with a "wire once
  per hooks instance" check.
- **Test:** Mount → unmount → mount the app; assert
  `len(app.hooks._registrations["on_streaming_start"]) == 1` after the second
  mount.

### M-AL-3: SessionIndex._flush_index races with switch_to_session execvp
- **Location:** `hermes_cli/tui/session_manager.py:121-138`, `services/sessions.py:232-281`
- **Problem:** `_flush_index` schedules a worker
  (`app.run_worker(_do_write, thread=True, group="session-index-flush")`).
  If the user triggers `switch_to_session` within the 0.2 s debounce window,
  the timer fires inside `on_unmount` cleanup or during the moments before
  `_pending_exec` runs `os.execvp`. `execvp` replaces the process image
  including all threads — any in-flight `_write_sync` worker that is
  mid-`json.dump` writing through the fcntl-locked file descriptor will be
  terminated mid-write. The fcntl lock is released by kernel on process
  death, but a partial `data = {...` truncated write leaves
  `sessions.json` corrupt; subsequent `SessionIndex.read()` falls back to
  the safe default at line 75 — *the loss is silent and the active session
  list disappears until next add_session()*.
- **Fix:** In `switch_to_session` (services/sessions.py:232), flush the index
  synchronously (call `idx.teardown()` or `idx._flush_index()` directly on
  the loop) before scheduling `_pending_exec`. Or guard `_flush_index`'s
  `run_worker` path with a check that the app is not about to execvp.
- **Test:** Stub `os.execvp` to a sentinel, schedule a `_pending_exec`,
  cause an `index.write()` 100 ms before exec; assert the on-disk file
  parses cleanly and contains the post-write data.

### M-AL-4: shutdown_services leaves stale service attributes on app
- **Location:** `hermes_cli/tui/app.py:1362-1384`
- **Problem:** `shutdown_services` calls `self._service_registry.pop(name)`
  but never deletes the corresponding attribute (`self._svc_io`,
  `self.feedback`, etc.). After shutdown the attributes still point to
  torn-down service instances. Reactive watchers that fire late (Textual
  may dispatch deferred messages after `on_unmount` returns) can call
  `self.feedback.flash(...)` against a `FeedbackService` whose internal
  scheduler is torn down. Most paths already gate on `_unmounting`, but
  several watchers don't (e.g. `on_workspace_updated` at app.py:1426
  has no `_unmounting` guard and dereferences `self._workspace_apply_perf_alarm`).
- **Fix:** After `svc.shutdown()` / `svc.teardown()`, also `delattr(self, name)`
  inside the loop. Make `__getattr__` raise a defined error
  ("service torn down") so post-unmount accesses fail loudly.
- **Test:** Mount → unmount → access `app.feedback`; assert it raises a
  defined exception, not a torn-down `flash()` call.

### M-AL-5: on_workspace_updated has no _unmounting guard
- **Location:** `hermes_cli/tui/app.py:1426-1463`
- **Problem:** Worker-thread `_run_git_poll_body` calls
  `self.app.post_message(WorkspaceUpdated(...))` (watchers.py:169) which is
  thread-safe. If the message is delivered after `on_unmount` sets
  `_unmounting = True`, `on_workspace_updated` proceeds to query
  `WorkspaceOverlay`, dereference `_workspace_apply_perf_alarm`, call
  `self._flash_hint` (which depends on `self.feedback`, popped by shutdown
  per M-AL-4), and access `self._svc_watchers` (also potentially popped).
  The `NoMatches` catch on line 1448 only covers the overlay query; later
  lines have no guard.
- **Fix:** Add `if self._unmounting: return` at the top, matching the
  established pattern in `watch_yolo_mode` / `watch_agent_running` / etc.
- **Test:** Set `app._unmounting = True`, post a `WorkspaceUpdated`, assert
  `on_workspace_updated` returns without dereferencing the perf alarm.

### M-AL-6: PaneManager._compute_widths can leave center_w below MIN_CENTER_W
- **Location:** `hermes_cli/tui/pane_manager.py:128-175`
- **Problem:** When initial center is too small the code redistributes
  deficit across sides (lines 161-171). Each side is clamped at MIN_SIDE_W;
  if both sides hit the floor (e.g. terminal narrow enough that
  `2*MIN_SIDE_W + MIN_CENTER_W > term_w`), the recomputed `center_w` will
  *still* be `< MIN_CENTER_W` and the second `return 0, term_w, 0` (line 173)
  fires. That part is correct. However: if exactly one side hits the floor
  while the other had room, the floored side absorbs less than its share
  but `right_share = deficit - left_share` is *not* re-derived from the
  remaining deficit — so the side that wasn't floored may still be larger
  than necessary and the final `center_w` can land between
  `MIN_CENTER_W - max(MIN_SIDE_W)` and `MIN_CENTER_W - 1`, then return
  SINGLE despite being recoverable. Minor — SINGLE is a safe fallback —
  but the layout flicker is visible.
- **Fix:** After `max(MIN_SIDE_W, …)` clamps either side, recompute the
  *actual* deficit absorbed by that side and grant the leftover to the
  other side (still clamped). Or iterate until stable / fall through.
- **Test:** Construct a terminal width that exercises the
  asymmetric-floor case, assert THREE mode is preserved when feasible.

---

## LOW (5 issues)

### L-AL-1: TimerHandle.one_shot doesn't check _unmounting
- **Location:** `hermes_cli/tui/_timer_handle.py:35-55`
- **Problem:** Callers that forget the `_unmounting` guard can arm timers
  past `on_unmount`. The `_app_timers` sweep at app.py:1224 runs once
  during teardown — a timer armed *after* the sweep leaks past shutdown.
- **Fix:** Add `if getattr(app, "_unmounting", False): raise RuntimeError(...)`
  at the top of `one_shot` / `interval`.
- **Test:** Set `app._unmounting = True`; call `_track_timer`; assert it
  raises (or returns a no-op handle).

### L-AL-2: _LAG_HANDLER file descriptor is never closed
- **Location:** `hermes_cli/tui/app_utils.py:20-39`
- **Problem:** The module-level `_LAG_HANDLER` is a singleton lazy-created
  `FileHandler`; nothing in `on_unmount` or `shutdown_services` closes it.
  Across test runs (where an app is constructed multiple times in one
  process) the handler persists, holding the file open — acceptable in
  production but creates FD churn in CI suites.
- **Fix:** Add `_LAG_HANDLER.close()` + `_lag_logger.removeHandler(_LAG_HANDLER)`
  to a `shutdown_lag_logger()` helper, called from `on_unmount` or service
  teardown. Or use `logging.shutdown()` at process exit (atexit).
- **Test:** Construct 100 apps in one process; assert the number of open
  FDs to `lag.log` stays at 1.

### L-AL-3: HeadlessSession swallows _on_complete failure as warning
- **Location:** `hermes_cli/tui/headless_session.py:193-205`
- **Problem:** `_on_complete` wraps the entire IPC notification path in
  one broad `except Exception`. SessionIndex.read could itself raise an
  unexpected error (corrupt JSON beyond JSONDecodeError, OSError); logging
  is correct but the comment "notification send failed" understates: if
  this block crashes inside the `finally` of `run()`, the writer is never
  closed (see H-AL-2) and the caller never learns the session ended.
- **Fix:** Narrow the except to `OSError`, then a separate `Exception`
  catch with `_log.exception` (loud). Move `self._writer.close()` to a
  separate finally that runs regardless.
- **Test:** Make `SessionIndex.read()` raise OSError, run
  `HeadlessSession.run()`, assert writer.close() still called and
  log line emitted.

### L-AL-4: SessionsService.init_sessions doesn't unregister timer on early return
- **Location:** `hermes_cli/tui/services/sessions.py:51-107`
- **Problem:** `init_sessions` returns early at line 60 if `enabled=False`
  without registering its timer. Fine. But on success it always pushes
  `_sessions_poll_timer` into `app._app_timers` (line 107) — the
  `set_interval` handle. `teardown()` (line 109) stops the listener but
  does NOT explicitly stop the poll timer; teardown relies on
  `on_unmount`'s `_app_timers` sweep. That works, but the timer keeps
  ticking between `teardown()` (called as service shutdown) and the
  `_app_timers` sweep that happens later in the same `on_unmount`. During
  that window the timer can call `poll_session_index` against a
  half-torn-down `_session_mgr` (its `_NotifyListener` is already stopped
  at line 121).
- **Fix:** Stop `_sessions_poll_timer` inside `teardown()`.
- **Test:** Mock teardown order: assert `_sessions_poll_timer.stop()` is
  called before `_NotifyListener.stop()` in the service teardown.

### L-AL-5: _SessionNotification.on_button_pressed nulls _timer without stopping it
- **Location:** `hermes_cli/tui/session_widgets.py:343-353`
- **Problem:** Pressing the "[switch]" button sets `self._timer = None`
  (line 349) without calling `self._timer.stop()`. The auto-dismiss
  timer continues to fire `_auto_dismiss` which sets visibility=False on
  an already-dismissed widget — harmless but the timer leaks until
  `on_unmount`.
- **Fix:** Add `if self._timer: self._timer.stop()` before nulling.
- **Test:** Press the switch button, advance fake-time past 5 s, assert
  `_auto_dismiss` is not invoked (or invoked exactly once due to the
  fire-then-deregister race).

---

## Summary

14 issues found: 3 HIGH, 6 MED, 5 LOW.

Standouts:
- **H-AL-1** (dead-code drop accounting) is the most consequential — every
  user-visible "output dropped" status reported via the write_output path
  is currently a no-op; the only working accounting is on the
  flush_output retry path. The previous AUD3-AL pass closed thread-safety
  issues around this code but did not catch the unreachable exception
  handler.
- **H-AL-3** (unbounded `_SessionNotification._queue`) is a slow memory
  leak that only manifests in users with many parallel sessions but has
  no upper bound at all — `_NotifyListener` caps per-batch but not
  cross-batch.
