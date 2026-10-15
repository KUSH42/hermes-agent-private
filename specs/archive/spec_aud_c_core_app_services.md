# Core App + Services — Bug Fixes Spec

**Status:** IMPLEMENTED  
**Date:** 2026-05-18  
**Branch base:** `feat/textual-migration`  
**Addresses:** H-AS-1, H-AS-2, H-AS-3, H-AS-4, H-AS-5, M-AS-4, M-AS-11  
**Test file:** `tests/tui/test_aud_c_core_services.py`  
**Estimated tests:** 22  

---

## Summary

Five HIGH issues across the app/services layer: the `/clear` animation guard can get permanently stuck on scheduling failure; `switch_to_session` silently drops `active_session_id` when the JSON RMW fails; `_pending_exec` runs after FeedbackService teardown with no recovery surface; lifecycle hooks swallow real exceptions at DEBUG level; and an aborted turn skips the streaming sentinel, leaving `_first_chunk_in_turn=False` so the next turn's `on_streaming_start` never fires. Two medium issues are included: `BashService.kill` leaves `_running=True` on `ProcessLookupError`, and session bar stays stale after `init_sessions` `NoMatches`.

---

## H-AS-1 — `/clear` animation guard stuck on scheduling failure

### Problem

`services/commands.py:205-206`:
```python
self.app._clear_animation_in_progress = True
self.app.run_worker(self.app._svc_commands.handle_clear_tui(), ...)
```

If `run_worker` fails to schedule (or any exception before `finally` in `handle_clear_tui` body), `_clear_animation_in_progress` stays `True` permanently. All subsequent `/clear` invocations are blocked for the session.

### Fix

Wrap the `run_worker` call in try/except:

```python
# commands.py, handle_clear_command (~line 205):
self.app._clear_animation_in_progress = True
try:
    self.app.run_worker(
        self.app._svc_commands.handle_clear_tui(),
        thread=False,
        group="clear",
    )
except Exception:
    _log.warning("handle_clear_command: failed to schedule worker; resetting guard", exc_info=True)
    self.app._clear_animation_in_progress = False
    return
```

The `finally` in `handle_clear_tui` handles the in-flight reset path — this only covers the scheduling failure path.

### Tests (3)

- `test_clear_guard_reset_on_scheduling_failure` — mock `run_worker` to raise; assert `_clear_animation_in_progress == False` after call
- `test_clear_guard_set_during_normal_schedule` — normal path; assert guard is `True` during worker run
- `test_clear_guard_cleared_by_finally_on_normal_completion` — `handle_clear_tui` completes normally; assert guard `False`

---

## H-AS-2 — `switch_to_session` silently drops session switch on `_rmw` failure

### Problem

`services/sessions.py:215-242`: `_rmw(_set_active, sync=True)` runs inside `try/except (RuntimeError, AttributeError, OSError)`. On failure it logs at DEBUG only, then fires `exit()` anyway — spawning the new process without updating `sessions.json`. The user believes the switch happened but `active_session_id` still points to the old session.

### Fix

On `_rmw` failure: flash an error to the user and return without switching:

```python
# sessions.py, switch_to_session (~line 217):
try:
    idx._rmw(_set_active, sync=True)
except (RuntimeError, AttributeError, OSError) as exc:
    _log.error("switch_to_session: failed to update active_session_id", exc_info=True)
    self.app._flash_hint(
        "Session switch failed — index write error. See log.",
        3.0,
        level=_FLASH_ERROR,
    )
    return  # do NOT proceed to exit() or on_session_switch
```

### Behavior table

| Scenario | Before | After |
|----------|--------|-------|
| `_rmw` succeeds | Switch proceeds ✓ | Switch proceeds ✓ |
| `_rmw` raises | Silent drop; new process starts; session index wrong | Error flashed; return without switching |
| `_rmw` raises + process spawned | Zombie sessions.json | No new process started |

### Tests (3)

- `test_switch_aborts_on_rmw_failure` — mock `_rmw` to raise `RuntimeError`; assert `exit()` NOT called
- `test_switch_flashes_error_on_rmw_failure` — mock `_rmw` to raise; assert `_flash_hint` called with error message
- `test_switch_proceeds_normally_on_success` — `_rmw` succeeds; `exit()` called (normal path)

---

## H-AS-3 — `_pending_exec` runs after FeedbackService teardown — no recovery on `execvp` failure

### Problem

`app.py:1237-1244`: `on_unmount` calls `_pending_exec()` AFTER `shutdown_services()`. If `os.execvp` raises (e.g. `FileNotFoundError`), `_log.exception` runs but the process continues in a half-torn-down state — no UI, all services dead.

### Fix

`app.py:1237–1244` — keep execution order as-is (post-shutdown is correct: `execvp` replaces the entire process, so DOM teardown first is intentional). Narrow the `except` clause to `OSError` and add `sys.exit(1)` so a failed `execvp` terminates the process rather than leaving it in a half-torn-down state with no UI or services:

```python
# app.py, on_unmount (~line 1237):
_exec = getattr(self, "_pending_exec", None)
if _exec is not None:
    self._pending_exec = None
    try:
        _exec()
    except OSError:
        _log.exception("execvp failed during unmount; terminating")
        sys.exit(1)
```

`app.py` has no module-level `import sys`. The only `sys` reference is `import sys as _sys` at line 1209, which is **inside `switch_to_session`** — a different method's local scope, not available to `on_unmount`. `on_unmount` therefore has no `sys` in scope. Adding a module-level `import sys` would work but is out of style with the existing alias pattern. The correct minimal fix is an inline import local to the handler, which avoids introducing a new module-level name entirely. Instead, add `import sys as _sys` inline inside the `except OSError` handler:

```python
    except OSError:
        import sys as _sys
        _log.exception("execvp failed during unmount; terminating")
        _sys.exit(1)
```

`_flash_hint` is intentionally omitted — services are torn down at this point and any UI call would be a no-op.

### Tests (3)

- `test_pending_exec_called_after_teardown` — assert `_exec` callable is invoked at the post-shutdown call site (mock shutdown confirms ordering)
- `test_pending_exec_oserror_exits` — mock `_exec` to raise `OSError`; assert `sys.exit(1)` called and exception is logged with `exc_info`
- `test_no_pending_exec_teardown_unaffected` — when `_pending_exec is None`, teardown unaffected and `sys.exit` never called

---

## H-AS-4 — Lifecycle hooks swallow real exceptions at DEBUG level

### Problem

`services/lifecycle_hooks.py` — five hooks use bare `except Exception` logged at DEBUG only. Operators at WARNING+ see nothing when a hook has a real bug.

### Fix

For each hook, narrow to the specific exception type(s) that legitimately arise at that call site; re-raise all others at WARNING.

**`lc_clear_streaming_blocks` (lines 254–259)**

`query_one(OutputPanel)` raises `NoMatches` when not yet mounted. `current_message` may be `None` (guarded). No `AttributeError` path exists given the `if msg is not None` guard.

```python
try:
    ...
except NoMatches:
    pass  # il-ex-1-exempt: OutputPanel not mounted; safe to skip
except Exception:
    _log.warning("lc_clear_streaming_blocks: unexpected exception", exc_info=True)
```

**`lc_restore_input_placeholder` (lines 264–275)**

`query_one("#input-area")` raises `NoMatches` when input widget not mounted. `hasattr` guards the `placeholder` assignment — no `AttributeError` path remains.

```python
except NoMatches:
    pass  # il-ex-1-exempt: input-area not mounted; safe to skip
except Exception:
    _log.warning("lc_restore_input_placeholder: unexpected exception", exc_info=True)
```

**`lc_chevron_done_pulse` (lines 277–286)**

`query_one("#input-chevron", _Static)` raises `NoMatches` when chevron not mounted. `_svc_spinner` access could raise `AttributeError` before service init completes.

```python
except (NoMatches, AttributeError):
    pass  # il-ex-1-exempt: chevron or spinner service not yet mounted; safe to skip
except Exception:
    _log.warning("lc_chevron_done_pulse: unexpected exception", exc_info=True)
```

**`lc_schedule_error_autoclear` (lines 299–312)**

No DOM query. `_timer.stop()` can raise if the Textual timer was already stopped or GC'd (no stable public exception type — treat as broad). Only the `_timer.stop()` call is in the try block; the `_track_timer` call is outside.

```python
except Exception:
    _log.debug("lc_schedule_error_autoclear: timer stop failed", exc_info=True)
    # il-ex-1-exempt: Textual timer stop raises unpredictably on already-stopped timers; safe to skip
```

(No narrowing possible: Textual exposes no public exception type for double-stop. Keep `except Exception` but upgrade log site to retain the debug level with justification — this site is already correct; no change needed beyond documenting it here.)

**`lc_cancel_error_timer` (lines 314–322)**

Same pattern as `lc_schedule_error_autoclear`: `_timer.stop()` only, no DOM query, same Textual double-stop risk.

```python
except Exception:
    _log.debug("lc_cancel_error_timer: timer stop failed", exc_info=True)
    # il-ex-1-exempt: Textual timer stop raises unpredictably on already-stopped timers; safe to skip
```

(Same ruling: `except Exception` is the correct scope here because Textual does not expose a public type for this failure. The two timer hooks are already at `_log.debug` with `exc_info=True` — no code change required; the spec documents why.)

### Tests (5)

- `test_lc_clear_streaming_blocks_swallows_no_matches` — `NoMatches` swallowed silently
- `test_lc_clear_streaming_blocks_logs_unexpected_exception` — `ValueError` logs at WARNING with `exc_info`
- `test_lc_restore_input_placeholder_swallows_no_matches` — `NoMatches` swallowed silently
- `test_lc_restore_input_placeholder_logs_unexpected_exception` — `ValueError` logs at WARNING with `exc_info`
- `test_lc_chevron_done_pulse_swallows_no_matches_and_attribute_error` — both narrow types swallowed; `ValueError` logs at WARNING

---

## H-AS-5 — Aborted turn skips sentinel — next turn loses `on_streaming_start`

### Problem

`services/io.py:67-91`: the consumer awaits `_output_queue.get()` indefinitely. When a turn aborts via `agent_running → False` without the agent sending a `None` sentinel (exception in agent thread before `flush_output`), the consumer stays stuck. `_first_chunk_in_turn` remains `False` (set to False after first chunk in prior turn), so the next turn's first chunk is mis-classified as continuation — `on_streaming_start` never fires, spinner and header state are wrong.

`watch_agent_running(False)` calls `output.flush_live()` but does NOT send a sentinel to reset `_first_chunk_in_turn`.

### Fix

In `watch_agent_running(False)` (or `IOService._handle_turn_abort`), enqueue a reset signal that the consumer recognises:

```python
# services/io.py — module level:
_TURN_ABORT_SENTINEL = object()  # distinct from None (normal flush sentinel)

# services/io.py, IOService._handle_turn_abort:
def _handle_turn_abort(self) -> None:
    """Called when agent_running transitions to False without a normal flush."""
    # Send a synthetic sentinel so consume_output can reset its closure-local
    # _first_chunk_in_turn back to True.  Do NOT set self._first_chunk_in_turn —
    # that variable is closure-local inside consume_output and is unreachable here.
    try:
        self._output_queue.put_nowait(_TURN_ABORT_SENTINEL)
    except asyncio.QueueFull:
        _log.warning("_handle_turn_abort: queue full, sentinel dropped")

# services/io.py, inside consume_output consumer loop:
if chunk is _TURN_ABORT_SENTINEL:
    _first_chunk_in_turn = True   # reset closure-local var directly
    if was_streaming:
        self._fire("on_streaming_end")
    continue
```

`_first_chunk_in_turn` is a **closure-local variable** declared at `io.py:65` inside `consume_output`. It is not an instance attribute and cannot be mutated from outside. The sentinel is the only correct reset path — the consumer sets its own local after receiving it.

Where `_TURN_ABORT_SENTINEL = object()` is a private sentinel distinct from `None` (the normal end sentinel).

### Behavior table

| Turn abort path | Before | After |
|----------------|--------|-------|
| Normal end (agent sends None) | `on_streaming_end` fires ✓ | Unchanged |
| Agent exception before flush | Consumer stuck; next turn loses `on_streaming_start` | Consumer resets on abort sentinel |
| `watch_agent_running(False)` | Sends no sentinel | Sends `_TURN_ABORT_SENTINEL` |

### Tests (5)

- `test_abort_sentinel_resets_first_chunk_flag` — drive consumer coroutine with abort sentinel then a real chunk; assert `on_streaming_start` fires (proving the closure-local was reset to `True`; cannot assert the local directly)
- `test_abort_sentinel_fires_streaming_end` — consumer was streaming; sentinel arrives; assert `on_streaming_end` fired
- `test_abort_sentinel_no_streaming_end_if_not_streaming` — abort sentinel arrives when not streaming; assert no spurious `on_streaming_end`
- `test_next_turn_gets_streaming_start_after_abort` — after abort, send first chunk of next turn; assert `on_streaming_start` fires
- `test_normal_none_sentinel_unaffected` — normal `None` sentinel still fires `on_streaming_end` correctly

---

## M-AS-4 — `BashService.kill` leaves `_running=True` on `ProcessLookupError`

### Problem

`services/bash_service.py:85-93`: `os.killpg(pgid, SIGTERM)` between SIGINT and SIGKILL can raise `ProcessLookupError` (process already dead). `ProcessLookupError` IS an `OSError` subclass and IS caught by `except OSError` at line 90 — but that branch only logs; it does NOT reset `_running = False`. A process that vanishes mid-SIGTERM leaves `_running=True`, blocking all subsequent bash commands.

### Fix

The existing escalation block (lines 69–93) has three separate handlers: `except PermissionError` (line 85), `except OSError` (line 90), and `except Exception` (line 92). `ProcessLookupError` is an `OSError` subclass, so it currently falls into the `except OSError` branch — which only logs, leaving `_running=True`.

Insert `except ProcessLookupError` immediately before the existing `except PermissionError` block:

```python
# bash_service.py, kill(), escalation block — add before existing except PermissionError:
        except ProcessLookupError:
            # Process already exited between SIGTERM send and handler; nothing to SIGKILL.
            self._running = False
            return
        except PermissionError:
            # existing block — unchanged
            ...
        except OSError:
            # existing block — unchanged
            ...
        except Exception:
            # existing block — unchanged
            ...
```

The `proc.wait(timeout=...)` calls at lines 72–73 and 77–78 early-return (`return`) when the process exits — `_running` is cleared by the worker's own `finally` clause in that case, so no fix is needed there. The new `except ProcessLookupError` handler covers only the case where the process disappears between `os.killpg(pgid, signal.SIGTERM)` and the next `proc.wait`.

### Tests (2)

- `test_kill_clears_running_on_process_lookup_error` — mock `os.killpg` to raise `ProcessLookupError`; assert `_running == False`
- `test_kill_running_cleared_after_sigkill` — normal kill path; `_running == False` after completion

---

## M-AS-11 — Session bar stale after `init_sessions` `NoMatches`

### Problem

`services/sessions.py:66-78`: if `SessionBar` is not yet mounted, `_session_records_cache` and `_session_active_id` get populated but the bar update is silently skipped. Bar remains stale until next `poll_session_index` tick (2s later).

### Fix

Schedule a deferred refresh when the bar isn't yet mounted:

```python
# sessions.py, init_sessions:
try:
    self._update_session_bar()
except NoMatches:
    # Bar not mounted yet; schedule refresh after next compose cycle
    self.app.call_after_refresh(self._update_session_bar_safe)
    # il-ex-1-exempt: SessionBar not yet mounted during startup; safe to skip synchronous update
```

Where `_update_session_bar_safe` wraps `_update_session_bar` with its own `NoMatches` handler.

### Tests (2)

- `test_init_sessions_schedules_deferred_refresh_when_bar_absent` — mock `query_one(SessionBar)` to raise `NoMatches`; assert `call_after_refresh` called
- `test_init_sessions_immediate_update_when_bar_present` — bar mounted; assert direct update (no deferred call)

---

## Implementation order

1. **H-AS-5** — streaming sentinel; no dependencies; prevents broken turn-start state
2. **H-AS-4** — lifecycle hook exception narrowing; mechanical; no functional change
3. **H-AS-1** — clear guard reset; trivial
4. **H-AS-2** — session switch abort on RMW failure
5. **H-AS-3** — pending exec order (architectural; verify teardown contract still holds)
6. **M-AS-4** — ProcessLookupError in bash kill
7. **M-AS-11** — session bar deferred refresh

---

## Test file layout

```python
# tests/tui/test_aud_c_core_services.py

class TestClearGuard:              # 3 tests  (H-AS-1)
class TestSessionSwitchAbort:      # 3 tests  (H-AS-2)
class TestPendingExecOrder:        # 3 tests  (H-AS-3)
class TestLifecycleHookExceptions: # 5 tests  (H-AS-4)
class TestTurnAbortSentinel:       # 5 tests  (H-AS-5)
class TestBashKillLookupError:     # 2 tests  (M-AS-4)
class TestSessionBarDeferred:      # 2 tests  (M-AS-11)
# Total: 22 tests
```

Tests use `types.SimpleNamespace` stubs for app and services. No full app mount required. `IOService` consumer tested via an `asyncio.Queue` and direct coroutine drive.
