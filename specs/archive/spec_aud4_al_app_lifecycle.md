# App + Lifecycle — AUD4-AL Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-AL-1, H-AL-2, H-AL-3, M-AL-1, M-AL-2, M-AL-3, M-AL-4, M-AL-5, M-AL-6, L-AL-1, L-AL-2, L-AL-3, L-AL-4, L-AL-5
**Test file:** `tests/tui/test_aud4_al_fixes.py`
**Estimated tests:** 15

---

## Summary

Close 14 issues against HEAD `fc7975c38` (post AUD3-AL) in `services/io.py`,
`headless_session.py`, `session_widgets.py`, `app.py`, `session_manager.py`,
`pane_manager.py`, `_timer_handle.py`, `app_utils.py`, and `services/sessions.py`.
All 14 audit findings verified against HEAD; none are pre-fixed. Highlights:
fix unreachable QueueFull accounting in `IOService.write_output` (drop
counters and `status_output_dropped` were silently dead), close
`OutputJSONLWriter` on headless shutdown so buffered lines don't get
dropped, cap `_SessionNotification._queue` to bound a slow leak, prevent
`SessionBar._rebuild` double-mount races, reset `_lifecycle_hooks_wired`
on unmount, clean up service attributes in `shutdown_services`, guard
`on_workspace_updated` against post-unmount delivery, and tighten 5 LOW
hygiene items (timer guard, lag handler close, narrow except in
`_on_complete`, sessions poll timer stop in teardown, `_SessionNotification`
timer stop on switch).

---

## H-AL-1 — `IOService.write_output` QueueFull accounting is dead code

### Problem

`hermes_cli/tui/services/io.py:187-219` — `write_output` schedules
`app._output_queue.put_nowait` via
`app._event_loop.call_soon_threadsafe(app._output_queue.put_nowait, text)`
(line 195). `call_soon_threadsafe` schedules the call to run *later* on
the event loop and returns immediately. Any `asyncio.QueueFull` raised by
`put_nowait` is raised inside the event loop, **not** in the calling
worker thread. The `except asyncio.QueueFull` handler at line 206 (which
records the drop, sets `status_output_dropped`, increments
`_io_dropped_chunks_this_turn`) is therefore unreachable. Dropped chunks
during the worker→loop submission path are never accounted for; the
user-facing "Output dropped" status flag is never raised;
`_io_dropped_chunks_this_turn` stays at 0, so `lc_clear_output_dropped`
never logs the warning either.

```python
# Current (io.py:192-219)
try:
    app._event_loop.call_soon_threadsafe(
        app._output_queue.put_nowait, text
    )
    if app._io_dropped_event.is_set():
        safe_call_from_thread(app, setattr, app, "status_output_dropped", False)
    qsize = app._output_queue.qsize()
    maxsize = app._output_queue.maxsize
    ...
except asyncio.QueueFull:   # UNREACHABLE — raised on loop thread, not here
    from hermes_cli.tui.perf import _queue_probe
    _queue_probe.record_drop()
    ...
```

### Fix

Schedule a wrapped callable that performs the `put_nowait` + accounting
on the loop thread, matching the pattern already used by `flush_output`
(io.py:227-260). Replace lines 192-219 with:

```python
def _put_or_drop() -> None:
    """Runs on the event loop thread. put_nowait + drop accounting."""
    try:
        app._output_queue.put_nowait(text)
        if app._io_dropped_event.is_set():
            app.status_output_dropped = False
        qsize = app._output_queue.qsize()
        maxsize = app._output_queue.maxsize
        if not app._io_pressure_event.is_set() and qsize >= maxsize * 3 // 4:
            app.status_output_pressure = True
        elif app._io_pressure_event.is_set() and qsize < maxsize // 2:
            app.status_output_pressure = False
    except asyncio.QueueFull:  # il-ex-1-exempt: queue overflow — handled by drop accounting below
        from hermes_cli.tui.perf import _queue_probe
        _queue_probe.record_drop()
        if not app.status_output_dropped:
            logger.warning(
                "IOService.write_output: output queue full (maxsize=%d); "
                "chunks will be dropped until consumer catches up",
                app._output_queue.maxsize,
            )
        app.status_output_dropped = True
        with app._io_dropped_lock:
            app._io_dropped_chunks_this_turn += 1

try:
    app._event_loop.call_soon_threadsafe(_put_or_drop)
except RuntimeError:  # il-ex-1-exempt: loop closed during shutdown — safe to skip
    pass
```

All assignments to reactives and shared state run on the loop thread, so
`safe_call_from_thread` wrappers are no longer needed inside
`_put_or_drop`. The outer `RuntimeError` catch remains to handle the
narrow "event loop already closed" race.

### Tests (2)

- `TestHAlWriteOutput::test_queuefull_increments_drop_counter` — build a
  fake app whose `_output_queue` is a real `asyncio.Queue(maxsize=1)`
  pre-filled to capacity; run a real event loop in a dedicated thread;
  call `write_output("x")` from a separate thread; advance the loop one
  iteration; assert `app._io_dropped_chunks_this_turn == 1` and
  `app.status_output_dropped is True`.
- `TestHAlWriteOutput::test_runtime_error_when_loop_closed` — set
  `app._event_loop` to a closed loop; call `write_output("x")`; assert
  no exception propagates and `_io_dropped_chunks_this_turn == 0`.

---

## H-AL-2 — `HeadlessSession` never closes its `OutputJSONLWriter`

### Problem

`hermes_cli/tui/headless_session.py:157-205` — `HeadlessSession.run()`
calls `self._cli.run()` inside `try / finally: self._on_complete()`.
`_on_complete` only sends an IPC notification — it never calls
`self._writer.close()`. When `HERMES_HEADLESS_BUFFERED_OUTPUT=1`,
`OutputJSONLWriter._buf` only flushes via `close()` or when the
line-count / interval thresholds trigger; on normal shutdown the trailing
buffered lines (anything below `_FLUSH_LINES=64` or younger than
`_FLUSH_INTERVAL_S=0.5s`) are silently dropped. The open file descriptor
is closed by Python's interpreter shutdown via `__del__` but its `_buf`
is not flushed first because there is no `__del__`.

### Fix

Add a dedicated `finally` for writer close so the writer is always closed
regardless of `_on_complete` success or failure. In
`headless_session.py:157-163`:

```python
def run(self) -> None:
    """Register PID in state.json, then run the CLI agent loop."""
    self._register_pid()
    try:
        self._cli.run()
    finally:
        try:
            self._on_complete()
        finally:
            try:
                self._writer.close()
            except Exception:  # il-ex-1-exempt: best-effort writer close on shutdown; OS error logged
                logger.warning("HeadlessSession.run: writer.close failed", exc_info=True)
```

The nested `try/finally` guarantees `_writer.close()` runs even when
`_on_complete()` raises (see L-AL-3).

### Tests (1)

- `TestHAlWriterClose::test_run_closes_writer_even_on_complete_error` —
  stub `_cli.run()` to a no-op; stub `_on_complete()` to raise
  `RuntimeError`; instantiate `HeadlessSession`; call `run()` (expect
  the RuntimeError to propagate); assert
  `session._writer._fp.closed is True`.

---

## H-AL-3 — `_SessionNotification._queue` is unbounded

### Problem

`hermes_cli/tui/session_widgets.py:305-308` — `_SessionNotification._queue:
list[dict]` is appended in `push()` (line 306) on every notification
dispatched from `_NotifyListener._handle` →
`SessionsService.handle_session_event` → `notif.push(event)`. Each batch
from a remote session is capped at 100 by `_NotifyListener`
(`_NOTIFY_BATCH_CAP`), but successive batches stack into `_queue` without
an upper bound. The widget drains one event every ~5 s (`_auto_dismiss`
timer). A burst of sessions firing IPC notifications (e.g. 10 background
workers completing simultaneously every minute) can grow `_queue`
indefinitely while the widget is `--visible`.

```python
# Current (session_widgets.py:305-308)
def push(self, event: dict) -> None:
    self._queue.append(event)
    if not self.has_class("--visible"):
        self._show_next()
```

### Fix

Cap `_queue` at 50 — drop **oldest** when full so the user always sees the
freshest events (consistent with the 5 s auto-dismiss UX). Add module-level
constant near the existing notification constants:

```python
_NOTIFY_QUEUE_CAP: int = 50  # H-AL-3: bound _SessionNotification._queue
```

Update `push`:

```python
def push(self, event: dict) -> None:
    self._queue.append(event)
    if len(self._queue) > _NOTIFY_QUEUE_CAP:
        # Drop oldest events; user sees the freshest. Log first overflow so it's traceable.
        excess = len(self._queue) - _NOTIFY_QUEUE_CAP
        del self._queue[:excess]
        _log.warning(
            "_SessionNotification: dropped %d oldest queued event(s) (cap=%d)",
            excess, _NOTIFY_QUEUE_CAP,
        )
    if not self.has_class("--visible"):
        self._show_next()
```

### Tests (1)

- `TestHAlQueueCap::test_queue_capped_drops_oldest` — instantiate
  `_SessionNotification` (no DOM mount; stub `_show_next` to no-op); call
  `push({"session_id": str(i)})` 200 times; assert
  `len(widget._queue) == _NOTIFY_QUEUE_CAP`; assert the queue's last
  element has `session_id == "199"` and the first element has
  `session_id == "150"` (newest 50 retained).

---

## M-AL-1 — `SessionBar._rebuild` double-mount race via `call_after_refresh`

### Problem

`hermes_cli/tui/session_widgets.py:72-105` — `_rebuild()` removes
existing children synchronously (lines 101-102) then schedules
`inner.mount(*_w)` via `call_after_refresh` (line 105). Two consecutive
calls within one event-loop tick (e.g. `update_sessions` fires twice
from `poll_session_index` + `refresh_session_records_from_index` during a
session-create burst) both pass the empty-children check, both schedule
mounts, and after the next refresh both lambdas execute. The second
rebuild's `for child in list(inner.children): child.remove()` does *not*
see the first lambda's not-yet-mounted widgets, so both callbacks mount
their full button set — producing duplicate session buttons.

### Fix

Use a generation counter — each `_rebuild` bumps it; the scheduled lambda
captures its generation and no-ops if a newer rebuild has been scheduled.
Add to `SessionBar.__init__` (insert after existing init lines; if no
explicit `__init__` exists, add one):

```python
def __init__(self, **kwargs: object) -> None:
    super().__init__(**kwargs)
    self._rebuild_gen: int = 0
```

(If `SessionBar` already inherits a no-arg `__init__`, add this method.)

Update `_rebuild` (replace lines 101-105):

```python
for child in list(inner.children):
    child.remove()
if widgets:
    self._rebuild_gen += 1
    my_gen = self._rebuild_gen
    _w = widgets

    def _mount_if_current() -> None:
        if self._rebuild_gen != my_gen:
            return  # superseded by a newer rebuild — no-op
        # Defensive: clear any children left by an interleaving fast path.
        for c in list(inner.children):
            c.remove()
        inner.mount(*_w)

    inner.call_after_refresh(_mount_if_current)
```

### Tests (1)

- `TestMedAl::test_rebuild_drops_stale_mount` — instantiate `SessionBar`
  with a stub `inner` whose `mount` is a spy and whose `children` is a
  mutable list; call `_rebuild` twice with different record sets in a
  row; fire both queued `call_after_refresh` callbacks; assert
  `mount` is called exactly **once** with the second set's widgets.

---

## M-AL-2 — `_lifecycle_hooks_wired` not reset on `on_unmount`

### Problem

`hermes_cli/tui/app.py:592, 1206, 1827` — `_lifecycle_hooks_wired` is
initialised `False` in `__init__` (line 592), set to `True` at the end of
`_register_lifecycle_hooks` (line 1827), but **never reset** on
`on_unmount` (line 1206 only sets `self._unmounting = True`). When
`shutdown_services` runs in `on_unmount`, `LifecycleService.teardown`
clears `_registrations` on the hooks registry. If the same app instance
is remounted (Textual permits this in tests and some restart flows),
`on_mount → _register_lifecycle_hooks` re-fires `wire_hooks` correctly,
but `register_service` (line 1359) now short-circuits incorrectly during
shutdown: it sees `_lifecycle_hooks_wired=True` and may attempt to wire
hooks on a service whose registry was just cleared.

### Fix

In `app.py:on_unmount` (immediately after `self._unmounting = True` at
line 1206), add:

```python
self._lifecycle_hooks_wired = False
```

No other changes. The `register_service` short-circuit gate
(`if self._lifecycle_hooks_wired and hasattr(...)`) then correctly skips
wiring during teardown until `_register_lifecycle_hooks` runs again on
remount.

### Tests (1)

- `TestMedAl::test_lifecycle_hooks_wired_reset_on_unmount` — instantiate
  a stub app via `types.SimpleNamespace` mimicking `HermesApp` (with
  `_lifecycle_hooks_wired=True`, `_unmounting=False`, `_app_timers=[]`,
  necessary service registry); call `HermesApp.on_unmount(stub)`
  (bound-method invocation); assert
  `stub._lifecycle_hooks_wired is False` and
  `stub._unmounting is True`.

---

## M-AL-3 — `SessionIndex._flush_index` worker races with `switch_to_session` execvp

### Problem

`hermes_cli/tui/session_manager.py:121-138` — `_flush_index` schedules a
worker (`app.run_worker(_do_write, thread=True, group="session-index-flush")`)
that performs the fcntl-locked `_write_sync` on a daemon thread. The
debounce timer that calls `_flush_index` can fire **after**
`switch_to_session` has already updated the active-id via `_rmw(sync=True)`
and queued `_pending_exec`. If `_flush_index`'s worker is still mid-write
when `_pending_exec` runs `os.execvp`, the process image is replaced and
the worker is terminated mid-`json.dump`. The fcntl lock is released by
the kernel on process death, but a partial `data = {...` truncated write
leaves `sessions.json` corrupt; subsequent `SessionIndex.read()` falls
back to the safe default at line 75 — *the loss is silent and the active
session list disappears until next add_session()*.

### Fix

`switch_to_session` already calls `idx._rmw(_set_active, sync=True)`
(`services/sessions.py:245`) before scheduling exec, which sets the
active id synchronously. However, any **other** queued writes from
unrelated `_rmw(..., sync=False)` callers can still be pending. Before
queueing `_pending_exec`, force a synchronous teardown of the index to
drain any pending debounced write.

In `services/sessions.py:switch_to_session`, **before** the
`self.app._pending_exec = lambda: ...` assignment (currently line 278),
insert:

```python
# M-AL-3 (AUD4): drain pending index writes synchronously before execvp.
# _flush_index's worker thread is terminated by execvp; an in-flight
# write leaves sessions.json corrupt. teardown() is idempotent and
# already calls _write_sync inline on the calling thread.
try:
    if self.app._session_mgr is not None:
        idx2 = getattr(self.app._session_mgr, "index", None)
        if idx2 is not None and hasattr(idx2, "teardown"):
            idx2.teardown()
except (OSError, RuntimeError):
    _log.warning(
        "switch_to_session: index drain failed; proceeding with execvp",
        exc_info=True,
    )
```

`SessionIndex.teardown()` (session_manager.py:140-159) atomically nulls
the timer + drains pending data + calls `_write_sync` on the current
thread — exactly the synchronous flush required before execvp.

### Tests (1)

- `TestMedAl::test_switch_to_session_drains_index` — build a stub app
  whose `_session_mgr.index` is a `MagicMock(spec=SessionIndex)` with
  `_pending_data = {"active_session_id": "old"}`; call
  `SessionsService.switch_to_session("new")`; assert
  `index.teardown.called is True` and that `teardown` was called
  **before** `app._pending_exec` was assigned (use `call_args_list`
  ordering on a `Mock` parent or compare `mock_calls`).

---

## M-AL-4 — `shutdown_services` leaves stale service attributes on app

### Problem

`hermes_cli/tui/app.py:1362-1384` — `shutdown_services` calls
`self._service_registry.pop(name)` (line 1373) but never deletes the
corresponding attribute (`self._svc_io`, `self.feedback`, etc., set in
`register_service` line 1358). After shutdown the attributes still point
to torn-down service instances. Reactive watchers or deferred messages
that fire after `on_unmount` returns (rare but observed in test flows)
can call `self.feedback.flash(...)` against a `FeedbackService` whose
internal scheduler is torn down. Most watchers gate on `_unmounting`,
but new code added without that guard (see M-AL-5) silently calls
torn-down services.

### Fix

After `svc.shutdown()` / `svc.teardown()`, also `delattr` the same name
from the app. Replace `app.py:1378-1384` with:

```python
try:
    if hasattr(svc, "shutdown"):
        svc.shutdown()
    elif hasattr(svc, "teardown"):
        svc.teardown()
except Exception:
    logger.warning("service shutdown failed", extra={"name": name}, exc_info=True)
try:
    delattr(self, name)
except AttributeError:  # il-ex-1-exempt: attribute already removed by service teardown; safe to skip
    pass
```

`delattr` is best-effort: a service whose teardown removed its own
attribute won't error. Do **not** override `__getattr__` to raise on
missing services — that would break Textual's own reflective attribute
queries.

### Tests (1)

- `TestMedAl::test_shutdown_services_removes_attrs` — build a stub app
  with `_service_registry = {"feedback": svc_mock}` and `app.feedback = svc_mock`;
  call `HermesApp.shutdown_services(stub)`; assert
  `not hasattr(stub, "feedback")` and `svc_mock.shutdown.called is True`.

---

## M-AL-5 — `on_workspace_updated` has no `_unmounting` guard

### Problem

`hermes_cli/tui/app.py:1426-1464` — worker-thread `_run_git_poll_body`
posts a `WorkspaceUpdated` message via `self.app.post_message(...)` which
is thread-safe. If the message is delivered after `on_unmount` sets
`_unmounting = True`, `on_workspace_updated` proceeds to query
`WorkspaceOverlay`, dereference `_workspace_apply_perf_alarm`, call
`self._flash_hint` (which depends on `self.feedback`, popped by
`shutdown_services` per M-AL-4), and access `self._svc_watchers` (also
potentially popped). The `NoMatches` catch on line 1448 only covers the
overlay query; later lines have no guard. The established pattern at
`watch_yolo_mode` / `watch_agent_running` / etc. is to short-circuit on
`_unmounting`.

### Fix

Add a guard as the first statement of `on_workspace_updated`
(`app.py:1426`):

```python
def on_workspace_updated(self, event: WorkspaceUpdated) -> None:
    if self._unmounting:
        return
    import time as _t
    ...
```

No other logic changes.

### Tests (1)

- `TestMedAl::test_on_workspace_updated_short_circuits_on_unmount` —
  build a stub app with `_unmounting=True` and a sentinel
  `_workspace_apply_perf_alarm = object()`; build a stub `WorkspaceUpdated`;
  call `HermesApp.on_workspace_updated(stub, event)`; assert no
  attribute access happened on `_workspace_apply_perf_alarm.observe`
  (use a `MagicMock` and assert `observe.called is False`).

---

## M-AL-6 — `PaneManager._compute_widths` asymmetric-floor causes premature SINGLE

### Problem

`hermes_cli/tui/pane_manager.py:128-175` — when initial center is too
small the code redistributes the deficit across sides (lines 161-170).
`left_share = deficit * left_w // total_side; right_share = deficit -
left_share`. Each side is then clamped at `MIN_SIDE_W`. If exactly one
side hits the floor while the other had room, the floored side absorbs
less than its computed share but `right_share` is **not** re-derived
from the remaining deficit — so the side that wasn't floored may still
be larger than necessary, and the final `center_w` lands below
`MIN_CENTER_W`. The fallback at line 173 (`return 0, term_w, 0`) fires
even though a feasible THREE layout exists. SINGLE is a safe fallback,
but the layout flicker is visible.

### Fix

After the initial clamp, recompute the actual deficit absorbed and
redistribute the leftover to the non-floored side (still clamped).
Replace the body of `if center_w < self.MIN_CENTER_W:` (lines 159-173)
with:

```python
if center_w < self.MIN_CENTER_W:
    deficit = self.MIN_CENTER_W - center_w
    total_side = left_w + right_w
    if total_side <= 2 * self.MIN_SIDE_W:
        return 0, term_w, 0
    left_share = deficit * left_w // total_side
    right_share = deficit - left_share
    new_left = max(self.MIN_SIDE_W, left_w - left_share)
    new_right = max(self.MIN_SIDE_W, right_w - right_share)
    left_absorbed = left_w - new_left
    right_absorbed = right_w - new_right
    absorbed = left_absorbed + right_absorbed
    if absorbed < deficit:
        # One side floored — push the leftover deficit onto the other side.
        leftover = deficit - absorbed
        if left_absorbed >= left_share:  # left absorbed at least its share; spare must go right
            new_right = max(self.MIN_SIDE_W, new_right - leftover)
        else:
            new_left = max(self.MIN_SIDE_W, new_left - leftover)
    left_w, right_w = new_left, new_right
    center_w = term_w - left_w - right_w
    if center_w < self.MIN_CENTER_W:
        return 0, term_w, 0
```

### Behavior table

| term_w | left_w | right_w | MIN_SIDE_W | MIN_CENTER_W | Current | Fix |
|--------|--------|---------|------------|--------------|---------|-----|
| 80 | 30 | 20 | 10 | 40 | SINGLE (center=29) | THREE (left=20, center=40, right=20) |
| 60 | 20 | 20 | 10 | 40 | SINGLE | SINGLE (both sides at floor → unchanged) |
| 90 | 25 | 25 | 10 | 40 | THREE (center=40 already) | THREE (unchanged) |

### Tests (1)

- `TestMedAl::test_asymmetric_floor_preserves_three` — instantiate
  `PaneManager` with `THREE_LEFT_W=30, THREE_RIGHT_W=20, MIN_SIDE_W=10,
  MIN_CENTER_W=40, _threshold_off=50, _threshold_wide=200`; call
  `_compute_widths(term_w=80, mode=LayoutMode.THREE)`; assert returned
  `(left, center, right)` has `center >= 40` (i.e. THREE preserved, not
  collapsed to `(0, 80, 0)`).

---

## L-AL-1 — `TimerHandle.one_shot` / `.interval` don't guard `_unmounting`

### Problem

`hermes_cli/tui/_timer_handle.py:35-67` — callers that forget the
`_unmounting` guard can arm timers past `on_unmount`. The `_app_timers`
sweep at `app.py:1224` runs once during teardown — a timer armed *after*
the sweep leaks past shutdown and may invoke its callback against a
torn-down app.

### Fix

Raise `RuntimeError` if the app is unmounting. Add this check to both
`one_shot` and `interval` after the existing thread-discipline check:

```python
# In one_shot (after the threading.main_thread() check, before holder = []):
if getattr(app, "_unmounting", False):
    raise RuntimeError("TimerHandle.one_shot called after app._unmounting=True")
```

Same line in `interval` (after its thread check). Re-raising — not
silently returning a no-op — matches the project exception policy ("fail
loud"). Callers that legitimately need post-unmount timers (none today
in the codebase) must explicitly bypass this gate.

### Tests (1)

- `TestLowAl::test_timer_handle_refuses_after_unmount` — build a stub
  app with `_unmounting=True`, `_app_timers=[]`; call
  `TimerHandle.one_shot(app, 0.1, lambda: None, name="t")`; assert
  `RuntimeError` is raised.

---

## L-AL-2 — `_LAG_HANDLER` file handle never closed

### Problem

`hermes_cli/tui/app_utils.py:20-39` — the module-level `_LAG_HANDLER` is
a singleton lazy-created `FileHandler`; nothing in `on_unmount` or
`shutdown_services` closes it. Across test runs (where an app is
constructed and torn down many times in one process) the handler
persists, holding the file open. This is acceptable in production
(single process) but creates FD churn in CI test suites — relevant to
`tests/tui/` which can run thousands of tests per session.

### Fix

Add a `shutdown_lag_logger()` helper next to `_log_lag`:

```python
def shutdown_lag_logger() -> None:
    """Close and detach the lag log file handler. Idempotent."""
    global _LAG_HANDLER
    with _LAG_HANDLER_LOCK:
        if _LAG_HANDLER is not None:
            try:
                _lag_logger.removeHandler(_LAG_HANDLER)
                _LAG_HANDLER.close()
            except Exception:  # il-ex-1-exempt: best-effort close; OS error logged
                logging.getLogger(__name__).debug(
                    "shutdown_lag_logger: close failed", exc_info=True
                )
            _LAG_HANDLER = None
```

Call it from `HermesApp.on_unmount` after `self._unmounting = True`:

```python
from hermes_cli.tui.app_utils import shutdown_lag_logger
shutdown_lag_logger()
```

### Tests (1)

- `TestLowAl::test_lag_logger_close_releases_handler` — call `_log_lag`
  twice to lazy-init; capture `_LAG_HANDLER` reference; call
  `shutdown_lag_logger()`; assert `app_utils._LAG_HANDLER is None` and
  the captured handler's `.stream.closed is True`.

---

## L-AL-3 — `HeadlessSession._on_complete` swallows everything as warning

### Problem

`hermes_cli/tui/headless_session.py:193-205` — `_on_complete` wraps the
entire IPC notification path in one broad `except Exception`. The
message "notification send failed" understates: `SessionIndex.read`
could itself raise unexpected errors (corrupt JSON, OSError on
`sessions.json` access); these get conflated with the IPC failure path
and silently logged as warnings. With H-AL-2's fix, `_writer.close()`
now runs regardless, but the misleading log message remains.

### Fix

Narrow the catch and split the message. Replace `_on_complete`
(`headless_session.py:193-205`):

```python
def _on_complete(self) -> None:
    from hermes_cli.tui.session_manager import SessionIndex, send_notification
    try:
        idx = SessionIndex(self._session_dir.parent / "sessions.json")
        active_id = idx.get_active_id()
    except (OSError, json.JSONDecodeError):
        logger.warning(
            "HeadlessSession._on_complete: failed to read session index",
            exc_info=True,
        )
        return
    except Exception:  # il-ex-1-exempt: unexpected index read failure — log loudly
        logger.exception(
            "HeadlessSession._on_complete: unexpected error reading session index"
        )
        return
    if active_id and active_id != self._session_id:
        try:
            send_notification(
                str(self._session_dir.parent / active_id / "notify.sock"),
                {
                    "type": "agent_complete",
                    "session_id": self._session_id,
                    "message": "agent finished",
                },
            )
        except OSError:
            logger.warning(
                "HeadlessSession._on_complete: notification send failed",
                exc_info=True,
            )
```

`json` import is needed at top of file if not already present (it is —
line 4).

### Tests (1)

- `TestLowAl::test_on_complete_index_read_oserror_logged` — patch
  `SessionIndex.__init__` to raise `OSError("disk full")`; instantiate
  `HeadlessSession`; call `_on_complete()`; capture logger output; assert
  a `WARNING` was logged with substring `"failed to read session index"`
  and the function returned without raising.

---

## L-AL-4 — `SessionsService.teardown` doesn't stop sessions poll timer

### Problem

`hermes_cli/tui/services/sessions.py:109-124` — `teardown` flushes the
index, stops `_notify_listener`, but does NOT stop
`app._sessions_poll_timer` (set on line 106). The timer is in
`app._app_timers` (line 107), so it will be swept by `on_unmount`'s
sweep — but `SessionsService.teardown` runs **before** that sweep in
`shutdown_services`'s `TEARDOWN_ORDER` loop. During the window between
`teardown()` returning and the `_app_timers` sweep, the poll timer can
fire `poll_session_index` against the just-torn-down
`_NotifyListener` (already stopped at line 121) and `_session_mgr`.

### Fix

Stop the poll timer **inside** `teardown` before the listener is
stopped. In `services/sessions.py:109` (start of `teardown`):

```python
def teardown(self) -> None:
    """Stop notify listener and poll timer on app exit."""
    # L-AL-4 (AUD4): stop poll timer first so poll callbacks don't fire
    # against a torn-down listener/session manager.
    poll_timer = getattr(self.app, "_sessions_poll_timer", None)
    if poll_timer is not None:
        try:
            poll_timer.stop()
        except Exception:  # il-ex-1-exempt: best-effort teardown; timer may already be stopped
            _log.debug(
                "SessionsService.teardown: poll timer stop failed", exc_info=True
            )
        self.app._sessions_poll_timer = None
    # SVC5-4: flush pending debounced SessionIndex writes before shutdown
    ...  # existing body unchanged
```

The `_app_timers` sweep still runs later and is harmless (Textual timer
`.stop()` is idempotent).

### Tests (1)

- `TestLowAl::test_teardown_stops_poll_timer_before_listener` — build a
  stub app with `_sessions_poll_timer` and `_notify_listener` as
  `MagicMock`s; call `SessionsService.teardown(stub)`; record the order
  of `.stop()` calls via a shared `call_order` list using
  `side_effect=lambda: call_order.append(...)`; assert
  `call_order == ["poll", "listener"]`.

---

## L-AL-5 — `_SessionNotification.on_button_pressed` nulls `_timer` without stopping it

### Problem

`hermes_cli/tui/session_widgets.py:343-353` — pressing the `[switch]`
button sets `self._timer = None` (line 349) without calling
`self._timer.stop()`. The auto-dismiss timer continues to fire
`_auto_dismiss` which sets visibility=False on an already-dismissed
widget — harmless but the timer leaks until `on_unmount`.

### Fix

Stop the timer before nulling. Replace lines 348-349:

```python
if sid:
    self.remove_class("--visible")
    if self._timer is not None:
        try:
            self._timer.stop()
        except Exception:  # il-ex-1-exempt: best-effort timer stop on switch; widget may be unmounted
            _log.debug(
                "_SessionNotification.on_button_pressed: timer stop failed",
                exc_info=True,
            )
    self._timer = None
    try:
        self.app._svc_sessions.switch_to_session(sid)
    except Exception:
        _log.warning(
            "_SessionNotification: switch_to_session failed", exc_info=True
        )
```

### Tests (1)

- `TestLowAl::test_switch_button_stops_timer` — instantiate
  `_SessionNotification` (no DOM); assign `widget._timer = MagicMock()`;
  fake an `event.button.id = "sn-switch"`; stub
  `widget.app._svc_sessions.switch_to_session`; set
  `widget._current_session_id = "sess-1"`; call `on_button_pressed(event)`;
  assert the captured timer mock's `.stop.called is True` and
  `widget._timer is None`.

---

## Test file layout

```python
# tests/tui/test_aud4_al_fixes.py

class TestHAlWriteOutput:    # 2 tests  (H-AL-1)
class TestHAlWriterClose:    # 1 test   (H-AL-2)
class TestHAlQueueCap:       # 1 test   (H-AL-3)
class TestMedAl:             # 6 tests  (M-AL-1..6, one per issue)
class TestLowAl:             # 5 tests  (L-AL-1..5, one per issue)
# Total: 15 runnable tests
```

All tests use `types.SimpleNamespace` / targeted `MagicMock` stubs. No
full app runs; widget-level tests instantiate widgets without mounting
(direct method invocation on the instance) — consistent with AUD3-AL
style.
