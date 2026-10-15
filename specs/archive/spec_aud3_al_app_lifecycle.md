# App + Lifecycle — AUD3-AL Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-AL-1, H-AL-3, M-AL-1..12, L-AL-1..11 (see `aud3_app_lifecycle.md`)
**Test file:** `tests/tui/test_aud3_al_fixes.py`
**Estimated tests:** ~26

---

## Summary

Close 25 issues in `app.py`, session/lifecycle services, pane_manager, and
io_boundary. H-AL-2 is dropped — `_guardrail_banners` and
`_emitted_guardrail_keys` are already cleared by
`FeedbackService.lc_dismiss_turn_warning_banner` (registered on
`on_turn_end_any` in `feedback.py:644-659`). Remaining highlights: define the
missing `action_show_toast` to make the silent resume-error path visible, fix
the JSONL rotation row-count desync that causes O(N²) disk amplification,
normalise `_unmounting` guards on 9 unguarded watchers (7 in M-AL-1 + 2
Event-mirror in M-AL-2), fix timer/worker races (emoji reload exclusive
group, chevron pulse clobber, SessionIndex flush off-loop, sessions poll
timer in `_app_timers`), and tighten 11 LOW hygiene items.

---

## H-AL-1 — `action_show_toast` missing

### Problem

`hermes_cli/tui/services/sessions.py:599-601` — `resume_session` worker
crash path calls `app.action_show_toast` via `safe_call_from_thread`:

```python
safe_call_from_thread(
    self.app, self.app.action_show_toast, "Resume failed — see logs", "error"
)
```

`HermesApp` has no `action_show_toast` method (single reference in codebase).
`safe_call_from_thread` resolves `app.action_show_toast` at call time;
`AttributeError` is raised and caught by the outer `except Exception` that
already logged the original crash. The user sees no feedback.

### Fix

Add to `hermes_cli/tui/app.py` (near other `action_*` methods, e.g. after
`action_show_commands` at line 2134):

```python
def action_show_toast(self, message: str, severity: str = "warning") -> None:
    """Surface a user-visible toast via the hint bar. Called via call_from_thread."""
    level = _FLASH_ERROR if severity == "error" else _FLASH_WARN
    self._flash_hint(message, 3.0, level=level)
```

`_FLASH_ERROR = 30` and `_FLASH_WARN = 20` are already defined at
`app.py:32-33`. Do not use `self.notify()` — the codebase exclusively uses
`_flash_hint` for programmatic hints; mixing in Textual's `notify()` would
create two parallel toast surfaces.

### Tests (2)

- `TestHAlToast::test_action_show_toast_error_routes_to_flash_error` — call
  `app.action_show_toast("msg", "error")`; assert `_flash_hint` was called
  with `level=_FLASH_ERROR`.
- `TestHAlToast::test_action_show_toast_warning_routes_to_flash_warn` — call
  `app.action_show_toast("msg", "warning")`; assert `_flash_hint` was called
  with `level=_FLASH_WARN`.

---

## H-AL-3 — JSONL writer rotation storm

### Problem

`hermes_cli/tui/headless_session.py:97-100` — `_rotate_locked` resets
`self._row_count = len(self._ring)` after rotation:

```python
self._fp = open(self._path, "a")   # line 99
self._row_count = len(self._ring)  # line 100
```

The ring has `maxlen=_MAX_ROWS`, so after first overflow
`len(self._ring) == _MAX_ROWS`. The next `write()` at line 67 does
`self._row_count += 1` → `_MAX_ROWS + 1`, which satisfies
`_row_count > _MAX_ROWS` → triggers another rotation immediately. Every
subsequent write rotates, causing O(N²) disk writes on headless sessions
emitting more than `_MAX_ROWS` lines.

### Fix

In `_rotate_locked` (`headless_session.py:97-100`), replace line 100:

```python
# before
self._row_count = len(self._ring)
# after
self._row_count = 0
```

After rotation the on-disk file contains the ring snapshot. Future writes
are net-new lines counted from 0, and rotation next fires only after
another `_MAX_ROWS` writes.

### Tests (1)

- `TestHAlRotation::test_no_rotation_storm` — instantiate
  `OutputJSONLWriter` with `max_lines=4`, write 20 lines, assert
  `_rotate_locked` was called ≤ 5 times (one per 4 lines) via a spy. Today
  fires ~16 times; after fix fires ~4 times.

---

## M-AL-1 — 7 watchers lack `_unmounting` guard

### Problem

`hermes_cli/tui/app.py:1586, 1602, 1824, 2064, 2382, 2390, 2399` —
`watch_yolo_mode`, `watch_agent_running`, `watch_turn_tokens_out`,
`watch_spinner_label`, `watch_fps_hud_visible`, `watch_browse_mode`,
`watch_browse_index` have no `_unmounting` guard. Lines 2522–2608 guard 14
other watchers consistently. `watch_agent_running` fires
`self.hooks.fire(...)` and mounts/mutates widgets against torn-down state.

### Fix

Add `if self._unmounting: return` as the first statement (after any docstring)
of each of the seven listed watchers. No other logic changes.

### Tests (1)

- `TestMedAl::test_all_watchers_short_circuit_on_unmount` — AST-enumerate
  `def watch_*` methods on `HermesApp`; assert each has an early-return guard
  `if self._unmounting: return` as its first non-docstring statement. The 7
  unguarded watchers fail today.

---

## M-AL-2 — `watch_status_output_dropped`/`watch_status_output_pressure` miss `_unmounting` guard

### Problem

`hermes_cli/tui/app.py:2532-2542` — both watchers set/clear
`_io_dropped_event` and `_io_pressure_event` (both `threading.Event`)
without guarding `_unmounting`. A final reactive transition after
`_unmounting=True` can flip an Event after `WatchersService.shutdown()` has
run.

### Fix

Add `if self._unmounting: return` as the first statement of
`watch_status_output_dropped` (`app.py:2532`) and
`watch_status_output_pressure` (`app.py:2538`).

### Tests (1)

- `TestMedAl::test_dropped_event_not_set_after_unmount` — set
  `app._unmounting = True`, fire `app.status_output_dropped = True`, assert
  `app._io_dropped_event.is_set() is False`.

---

## M-AL-3 — `_NotifyListener` no backpressure on event flood

### Problem

`hermes_cli/tui/session_manager.py:443-475` — `_handle` submits one
`safe_call_from_thread` per newline-delimited event. A misbehaving peer
sending thousands of lines can flood Textual's asyncio task queue. The
4-worker `ThreadPoolExecutor` at line 377 only parallelises socket reads;
each parsed line still schedules a separate call on the event loop.

### Fix

In `_handle` (`session_manager.py:443`), accumulate events into a list
before dispatching. After the `for line in buf.split(b"\n")` loop, call
`safe_call_from_thread` once with a batch dispatcher:

```python
events_batch: list[dict] = []
for line in buf.split(b"\n"):
    line = line.strip()
    if not line:
        continue
    try:
        events_batch.append(json.loads(line))
    except json.JSONDecodeError:
        pass
if len(events_batch) > _NOTIFY_BATCH_CAP:
    logger.warning(
        "_NotifyListener: dropping %d excess events (cap=%d)",
        len(events_batch) - _NOTIFY_BATCH_CAP, _NOTIFY_BATCH_CAP,
    )
    events_batch = events_batch[:_NOTIFY_BATCH_CAP]
if events_batch:
    self._dispatch_batch(events_batch)
```

Add `_NOTIFY_BATCH_CAP: int = 100` at module level. In `__init__`
(`session_manager.py:364`), replace the existing per-event lambda:

```python
# before
self._on_event: Callable[[dict], None] = lambda ev: _scft(app, on_event, ev)
# after — batch dispatcher replaces per-event dispatch
self._dispatch_batch: Callable[[list[dict]], None] = (
    lambda evs: _scft(app, lambda: [on_event(e) for e in evs])
)
```

Remove `self._on_event` entirely. Remove the old per-line
`self._on_event(json.loads(line))` call and its surrounding `RuntimeError`
and `Exception` catches from `_handle` (those exception types are handled
in the batch loop above).

### Tests (1)

- `TestMedAl::test_event_flood_coalesced` — call `_handle` directly with a
  500-line byte payload, assert `safe_call_from_thread` is called exactly
  once (not 500 times).

---

## M-AL-4 — `SessionIndex._flush_index` runs sync flock I/O on the event loop

### Problem

`hermes_cli/tui/session_manager.py:118-127` — `_flush_index` is a timer
callback running on the event loop. It acquires `_thread_lock` and calls
`_write_sync`, which does `fcntl.flock` + `json.dumps` + disk write. On slow
filesystems (NFS, encrypted home) this stalls the event loop.

### Fix

In `_flush_index`, offload the sync write to a worker thread:

```python
def _flush_index(self) -> None:
    with self._thread_lock:
        data = self._pending_data
        self._pending_data = None
        self._dirty = False
        self._pending_write_timer = None
    if data is not None:
        app = self._app
        if app is not None and not getattr(app, "_unmounting", False):
            app.run_worker(lambda: self._write_sync(data), thread=True,
                           group="session-index-flush")
        else:
            self._write_sync(data)
```

The `_write_sync` call is unchanged; the path just moves off the event loop.

### Tests (1)

- `TestMedAl::test_flush_index_off_loop` — patch `_write_sync` with a
  slow stub; fire the timer; assert the event loop is not blocked (a
  separate `set_timer` fires within 20 ms while `_write_sync` is "running").

---

## M-AL-5 — emoji reload worker race on rapid resize

### Problem

`hermes_cli/tui/app.py:1112-1135` — two consecutive resizes reporting
different `(cpw, cph)` launch two concurrent `run_worker` calls. Both call
`registry.reload_normalized` concurrently; the registry internals are not
designed for parallel rebuilds. No `exclusive=True` or re-entry flag.

### Fix

In `_maybe_reload_emoji` (`app.py:1126`), change the `run_worker` call to:

```python
self.run_worker(_emoji_reload_worker, thread=True,
                group="emoji-reload", exclusive=True)
```

`exclusive=True` cancels any in-flight worker in the same group before
starting the new one.

### Tests (1)

- `TestMedAl::test_resize_burst_cancels_prior_reload` — patch
  `registry.reload_normalized` with a counter; fire two `_maybe_reload_emoji`
  calls with different `(cpw, cph)` 5 ms apart; assert at most one
  `reload_normalized` call completes.

---

## M-AL-6 — `_pending_resize` not cleared in `on_unmount`

### Problem

`hermes_cli/tui/app.py:584, 1107, 1141-1144` — `_pending_resize` is set to
the latest `Resize` event in `on_resize` and cleared in `_flush_resize`.
If `_unmounting` flips between `on_resize` and the debounce fire, the field
is left non-None and the comment at line 1145 ("event object is short-lived")
misleads future maintainers.

### Fix

In `on_unmount` (`app.py:1190`), add `self._pending_resize = None` after the
`_unmounting = True` assignment. Update (or delete) the misleading comment at
line 1145.

### Tests (1)

- `TestMedAl::test_pending_resize_cleared_on_unmount` — call
  `app.on_resize(fake_event)`, set `app._unmounting = True`, call
  `app.on_unmount()`, assert `app._pending_resize is None`.

---

## M-AL-7 — `_sessions_poll_timer` uses raw `set_interval`, bypasses `_app_timers`

### Problem

`hermes_cli/tui/services/sessions.py:106` — `set_interval` returns a handle
stored in `app._sessions_poll_timer` which is swept by the hardcoded tuple
in `on_unmount` (`app.py:1202-1208`). This is inconsistent with
`_track_timer`-registered handles in `_app_timers` and relies on the tuple
never losing that name.

### Fix

`poll_session_index` does not self-reschedule; the recurrence comes from
`set_interval`. `_track_timer` is one-shot (`_TimerHandle.one_shot`) so
cannot replace `set_interval` directly. Instead, keep `set_interval` and
register the returned handle in `_app_timers`:

In `SessionsService.init_sessions` (`services/sessions.py:106`), after the
existing assignment, add:

```python
self.app._sessions_poll_timer = self.app.set_interval(2.0, self.poll_session_index)
self.app._app_timers.append(self.app._sessions_poll_timer)  # ensure swept by _app_timers
```

Remove `_sessions_poll_timer` from the hardcoded sweep tuple in
`app.on_unmount` (`app.py:1202-1208`). The handle is now in `_app_timers`
and swept automatically. (Keep `_sessions_poll_timer` attr for the existing
`if self.app._sessions_poll_timer: self.app._sessions_poll_timer.stop()` in
`SessionsService.teardown` — that explicit stop still runs before the
`_app_timers` sweep, which is harmless.)

### Tests (1)

- `TestMedAl::test_sessions_poll_timer_in_app_timers` — after `init_sessions`,
  assert `app._sessions_poll_timer` is an element of `app._app_timers`.

---

## M-AL-8 — `_pending_exec` argv0 not resolved to absolute path

### Problem

`hermes_cli/tui/services/sessions.py:275-278` — the deferred exec callback
captures `_sys.argv[0]` at definition time. If `argv[0]` is a relative path
and CWD changes during teardown, `os.execvp` fails with `FileNotFoundError`.
No guard at construction time.

### Fix

In `switch_to_session` where `_pending_exec` is constructed
(`services/sessions.py:275`), resolve the path:

```python
import os as _os
_argv0 = _os.path.abspath(_sys.argv[0])
```

Use `_argv0` in the exec lambda instead of `_sys.argv[0]`. Log the resolved
path via `_log.debug("switch_to_session: exec will use argv0=%r", _argv0)`
before `app.exit()`.

### Tests (1)

- `TestMedAl::test_execvp_uses_absolute_path` — capture the lambda stored in
  `app._pending_exec`; inspect its `__code__` or closure; assert the
  captured argv0 is an absolute path (starts with `/`).

---

## M-AL-9 — `lc_reset_turn_state` missing `**_`

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py:222` — signature is
`def lc_reset_turn_state(self) -> None:`. Every other `lc_*` hook accepts
`**_: object`. A future caller passing `fire("on_turn_start", reason="resume")`
raises `TypeError` — the hooks framework catches `Exception` and logs,
silently dropping the turn-start reset (next turn starts with stale
`_turn_tool_calls`, `_response_token_window`, etc.).

### Fix

Change line 222 in `services/lifecycle_hooks.py`:

```python
# before
def lc_reset_turn_state(self) -> None:
# after
def lc_reset_turn_state(self, **_: object) -> None:
```

### Tests (1)

- `TestMedAl::test_all_lc_hooks_accept_kwargs` — AST-walk `services/*.py`
  for methods whose name starts with `lc_`; assert each has a `VAR_KEYWORD`
  parameter in its signature.

---

## M-AL-10 — `dismiss_top_modal` broken-dismiss leaves predecessor `--modal-suppressed`

### Problem

`hermes_cli/tui/app.py:735-766` — when `dismiss_overlay()` raises,
`_force_pop_and_refocus` calls `pop_modal(top)`. If `top` already removed
itself from `_modal_stack` before raising, `pop_modal` hits
`_modal_stack.remove(overlay)` → `ValueError` → early `return` without
calling the un-suppression code. The predecessor widget stays dimmed
indefinitely.

### Fix

In `pop_modal` or `_force_pop_and_refocus`, ensure un-suppression runs even
on `ValueError`. The cleanest site is in the `ValueError` branch of
`pop_modal` (wherever it lives in the Textual base or app override). If
`pop_modal` is not overridden in `app.py`, add the un-suppression explicitly
in `_force_pop_and_refocus` after the `pop_modal` call:

```python
# In _force_pop_and_refocus, after the pop_modal try/except:
if self._modal_stack:
    try:
        self._modal_stack[-1].remove_class("--modal-suppressed")
    except Exception:  # il-ex-1-exempt: best-effort suppression removal; widget may be unmounted
        pass
```

### Behavior table

| Situation | Expected after fix |
|---|---|
| `dismiss_overlay` succeeds | Unchanged (un-suppression via normal pop path) |
| `dismiss_overlay` raises, `top` already off stack | Predecessor un-suppressed via `_force_pop_and_refocus` |
| `dismiss_overlay` raises, `top` still on stack | `pop_modal` removes and un-suppresses (existing path) |

### Tests (1)

- `TestMedAl::test_predecessor_uncovered_after_broken_dismiss` — push overlay
  A (A gets `--modal-suppressed` when B pushed), push overlay B, make B's
  `dismiss_overlay` raise AND pre-remove B from stack, call
  `dismiss_top_modal`, assert A does not have `--modal-suppressed`.

---

## M-AL-11 — late-registered services silently skip `wire_hooks`

### Problem

`hermes_cli/tui/app.py:1793-1809` — `_register_lifecycle_hooks` iterates
`_service_registry.values()` in `on_mount`. Any service registered after
`on_mount` has no hooks wired. There is no warning and no re-run mechanism.

### Fix

Add `_lifecycle_hooks_wired: bool = False` to `HermesApp.__init__`. At the
end of `_register_lifecycle_hooks`, set `self._lifecycle_hooks_wired = True`.
In `register_service`, after the registry insertion, add:

```python
if self._lifecycle_hooks_wired and hasattr(instance, "wire_hooks"):
    instance.wire_hooks(self.hooks)
```

### Tests (1)

- `TestMedAl::test_late_service_wire_hooks_called` — after pilot mount,
  register a stub service with a `wire_hooks` mock; assert the mock was
  called exactly once.

---

## M-AL-12 — `lc_clear_streaming_blocks` does not reset `_streaming_tool_count`

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py:260-271` — the hook clears
`app._active_streaming_blocks` but does not reset
`app._streaming_tool_count` (a reactive). If a turn ends with entries in the
dict (agent crash, abort), the count reactive stays non-zero and the
StatusBar badge lingers until the next explicit reset.

### Fix

After `app._active_streaming_blocks.clear()` (`lifecycle_hooks.py:263`),
add:

```python
app._streaming_tool_count = 0
```

### Tests (1)

- `TestMedAl::test_lc_clear_streaming_blocks_resets_count` — seed
  `app._active_streaming_blocks` with 3 stub entries and set
  `app._streaming_tool_count = 3`, fire `on_turn_end_any`, assert
  `app._streaming_tool_count == 0`.

---

## LOW-tier fixes (L-AL-1..11)

### L-AL-1 — `_lag_logger` lazy-init race adds duplicate handlers

**Problem:** `hermes_cli/tui/app_utils.py:20-38` — comment claims
"GIL makes `_LAG_HANDLER` assignment atomic on CPython" but two concurrent
first calls can both pass the `if _LAG_HANDLER is None` check, add two
`FileHandler` instances, and write every lag message twice.

**Fix:** Replace the bare `global _LAG_HANDLER` guard with a
`threading.Lock`:

```python
_LAG_HANDLER_LOCK = threading.Lock()
# ...
def _log_lag(msg: str) -> None:
    global _LAG_HANDLER
    with _LAG_HANDLER_LOCK:
        if _LAG_HANDLER is None:
            ...
    _lag_logger.debug(msg)
```

**Test:** `TestLowAl::test_lag_logger_singleton` — race two threads into
`_log_lag`; assert `len(_lag_logger.handlers) == 1`.

---

### L-AL-2 — `_FORBIDDEN_PATH_CHARS` over-rejects valid Unix filenames

**Problem:** `hermes_cli/tui/io_boundary.py:79` — `&` and `|` are legal POSIX
filename characters but `_validate_path` rejects them.

**Fix:** Split into two sets:

```python
_FORBIDDEN_SHELL_CHARS: set[str] = {';', '|', '&', '$', '`', '\n', '\r', '\x00'}
_FORBIDDEN_FS_CHARS: set[str] = {'\x00', '\n', '\r'}
```

Use `_FORBIDDEN_FS_CHARS` in `_validate_path`; keep `_FORBIDDEN_SHELL_CHARS`
for URL/shell-derived validation sites (lines 181, 189).

**Test:** `TestLowAl::test_q_and_a_md_path_allowed` — assert
`_validate_path("Q&A.md")` does not raise; today it raises `IOBoundaryError`.

---

### L-AL-3 — `OutputJSONLWriter.__init__` opens file on caller thread

**Problem:** `hermes_cli/tui/headless_session.py:40` — `open(self._path, "a")`
runs on whatever thread calls the constructor. If called from the event loop
on a slow filesystem, this stalls the loop.

**Fix:** Add a contract comment: "This constructor must be called from a
worker thread or the headless-session startup path, not the event loop." No
code change required; this is a documentation-only fix.

**Test:** No runnable test (doc only). Add a comment to the constructor.

---

### L-AL-4 — `_NotifyListener.stop` uses `executor.shutdown(wait=False)`

**Problem:** `hermes_cli/tui/session_manager.py:391-403` — `wait=False` lets
in-flight workers continue running after `stop()` returns. These workers may
still call `safe_call_from_thread` on an unmounting app.

**Fix:** Change line 403 to:

```python
self._executor.shutdown(wait=True, cancel_futures=True)  # Python 3.9+
```

`cancel_futures=True` prevents pending (not-yet-started) submissions from
running; started workers finish quickly (they only `recv` + `json.loads`).

**Test:** `TestLowAl::test_no_callback_after_stop` — race `_handle` with
`stop()`; assert `on_event` not called more than once after `stop()` returns.

---

### L-AL-5 — `KNOWN_SLASH_COMMANDS` computed at import time

**Problem:** `hermes_cli/tui/app_constants.py:29` — `KNOWN_SLASH_COMMANDS`
is a `frozenset` computed at import. Runtime-registered commands are silently
absent.

**Fix:** Expose `refresh_known_slash_commands()` that rebuilds the module-
level `KNOWN_SLASH_COMMANDS` from `COMMAND_REGISTRY`. Call it after dynamic
registration.

**Test:** `TestLowAl::test_dynamic_command_visible_after_refresh` — register
a new command, call `refresh_known_slash_commands()`, assert the new name is
in `KNOWN_SLASH_COMMANDS`.

---

### L-AL-6 — `RegistrationHandle` not frozen

**Problem:** `hermes_cli/tui/services/lifecycle_hooks.py:42-45` — plain
`@dataclass` (mutable). Caller can accidentally corrupt `_id` or
`_transition`, silently breaking `unregister`.

**Fix:** Change to `@dataclass(frozen=True)`.

**Test:** `TestLowAl::test_handle_frozen` — assert assigning
`handle._id = 999` raises `FrozenInstanceError`.

---

### L-AL-7 — `_int_or_none` crashes on non-numeric string

**Problem:** `hermes_cli/tui/pane_manager.py:402-403` — `int(v)` raises
`ValueError` on `v=""` or `v="wide"`, propagating to `__init__` with an
opaque traceback.

**Fix:**

```python
def _int_or_none(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        _log.warning("pane_manager: ignoring non-integer override %r", v)
        return None
```

**Test:** `TestLowAl::test_string_default_left_w_falls_back` — pass
`cfg={"layout_v2": {"default_left_w": "wide"}}` to pane_manager; assert no
exception and `_left_w_override is None`.

---

### L-AL-8 — `send_notification` conflates distinct failure modes

**Problem:** `hermes_cli/tui/session_manager.py:478-488` — returns `False`
on any `OSError`, losing the distinction between "no listener running" and
"listener busy/backlogged".

**Fix:** Return a named result. Minimal approach: return `False` as before
but add a `_log.debug` with `exc_info=True` distinguishing `ConnectionRefusedError`
(no listener) from other `OSError` (listener busy/error):

```python
except ConnectionRefusedError:
    return False  # no listener — expected; no log noise
except OSError:
    _log.debug("send_notification: OSError (listener busy or error)", exc_info=True)
    return False
```

**Test:** `TestLowAl::test_send_notification_connection_refused_silent` —
assert `ConnectionRefusedError` path does not log; assert other `OSError`
path does log at DEBUG.

---

### L-AL-9 — chevron pulse timer clobbers active phase on fast re-submit

**Problem:** `hermes_cli/tui/services/lifecycle_hooks.py:291-302` —
`lc_chevron_done_pulse` schedules a 0.4 s timer via `_track_timer` with a
lambda that calls `set_chevron_phase("")`. If the user re-submits within
0.4 s, the timer fires and clears the `--phase-stream` phase mid-turn.

**Fix:** Guard the lambda with an `agent_running` check:

```python
app._track_timer(
    0.4,
    lambda: app._svc_spinner.set_chevron_phase("")
            if not app.agent_running else None,
    name="lifecycle.chevron_clear",
)
```

**Test:** `TestLowAl::test_pulse_does_not_override_active_phase` — fire
`on_turn_end_success`, then within 0.4 s set
`app._svc_spinner.set_chevron_phase("--phase-stream")` and
`app.agent_running = True`, advance clock 0.5 s, assert phase is still
`--phase-stream`.

---

### L-AL-10 — `_HermesScreen._forward_event` broad `except Exception`

**Problem:** `hermes_cli/tui/app.py:226-228` — `except Exception` masks bugs
in `get_widget_at`. Only `NoMatches`, `RuntimeError`, `AttributeError` are
expected.

**Fix:** Narrow the except:

```python
except (NoMatches, RuntimeError, AttributeError):  # il-ex-1-exempt: right-click DOM miss; next click retries
    return
```

**Test:** `TestLowAl::test_forward_event_propagates_unexpected_errors` —
monkeypatch `get_widget_at` to raise `ValueError`; call `_forward_event`;
assert `ValueError` propagates (is not swallowed).

---

### L-AL-11 — `SpawnError` dead class

**Problem:** `hermes_cli/tui/io_boundary.py:107-108` — `class SpawnError`
is never instantiated (grep confirms); docstring says "Reserved for Phase C+.
Dead code — never instantiated in Phase A/B." Phase C is not tracked in any
open spec.

**Fix:** Delete the class.

**Test:** `TestLowAl::test_spawnerror_removed` — assert
`not hasattr(io_boundary, "SpawnError")`.

---

## Implementation order

1. **H-AL-3** (rotation reset) — single-line fix; no dependencies.
2. **H-AL-1** (add `action_show_toast`) — observability fix; no dependencies.
3. **M-AL-9** (`lc_reset_turn_state **_`) — signature fix; blocks nothing but
   is quick and unblocks future `on_turn_start` kwargs.
4. **M-AL-12** (`lc_clear_streaming_blocks` count reset) — single-line; no
   dependencies.
5. **M-AL-1** + **M-AL-2** (`_unmounting` guards) — batch together; all in
   `app.py`; no ordering constraint between them.
6. **M-AL-10** (modal suppression recovery) — safe standalone.
7. **M-AL-11** (`_lifecycle_hooks_wired`) — requires `on_mount` area edit;
   safe after M-AL-1.
8. **M-AL-5** (emoji reload `exclusive=True`) — one-liner; no dependencies.
9. **M-AL-6** (`_pending_resize` on_unmount clear) — safe standalone.
10. **M-AL-3** (NotifyListener backpressure) — larger refactor; do after
    other MED items are settled.
11. **M-AL-4** (SessionIndex flush off-loop) — requires worker thread change;
    do after M-AL-3.
12. **M-AL-7** (`_sessions_poll_timer` via `_track_timer`) — requires verifying
    recurrence pattern; do after M-AL-4.
13. **M-AL-8** (`_pending_exec` absolute path) — in `sessions.py`; safe last.
14. **L-AL-1..11** — any order; batch by file.

---

## Test file layout

```python
# tests/tui/test_aud3_al_fixes.py

class TestHAlToast:        # 2 tests (H-AL-1)
class TestHAlRotation:     # 1 test  (H-AL-3)
class TestMedAl:           # 12 tests (M-AL-1..12, one per issue)
class TestLowAl:           # 11 tests (L-AL-1..11, one per issue; L-AL-3 is doc-only — comment test)
# Total: ~26 runnable tests
```

All tests use `types.SimpleNamespace` / targeted mocks. No full app runs
unless a widget requires a mounted DOM (M-AL-10 and M-AL-11 need
`run_test`/pilot; all others are unit-level).
