# TUI Spec 05 — Thread / state discipline hardening

**Date:** 2026-05-13
**Status:** IMPLEMENTED (2026-05-13)
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (THR-1..THR-4, THR-7..THR-12, THR-14)
**Severity:** HIGH (THR-1..4); MED for the rest

---

## 1. Problem

Eleven thread-discipline gaps across 9 files:

| ID    | Where                                                      | Issue                                                                                                      |
|-------|------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| THR-1 | `tools_overlay.py:482-486, :509`                           | `_rebuild_in_flight` cleared in `_rebuild`'s prologue → guard self-defeating; concurrent ticks can stack.  |
| THR-2 | `overlays/config.py:452-471, :482`                        | `_prefetch_all_providers` and `_fetch_provider_models` write `_provider_list_cache`/`_model_cache` from a worker thread; memory-ordering hazard. |
| THR-3 | `services/sessions.py:18` (`SessionsService`)              | `SessionsService` has no `teardown()` method, so `app._notify_listener` is never stopped on normal exit → stale `notify.sock` files. |
| THR-4 | `session_manager.py:281`                                   | `_NotifyListener._run` spawns an unbounded daemon thread per accepted connection.                          |
| THR-7 | `services/tools.py:252, 259-285`                           | `_state_lock` is `threading.RLock`; the docstring says re-entry is rejected by a `threading.local()` depth guard, so `RLock` adds no benefit and silently masks misuse. |
| THR-8 | `tool_panel/_footer.py:381-385`                            | `_render_in_worker`: `call_from_thread` failure catches all `Exception` with `_log.exception`, so normal shutdown `RuntimeError` is logged at ERROR on every exit. |
| THR-9 | `widgets/anim_config_panel.py:567, 785`                    | Two `self.app.set_timer(N, lambda: None)` calls (dead code, confirmed by `grep -rn "set_timer.*lambda.*None" hermes_cli/`). |
| THR-10| `media_player.py:230-231`                                  | `MpvPoller.stop()` sets the stop event but never `join`s the thread; caller cannot know when the thread exits. |
| THR-11| `services/clipboard.py:56-84`                              | `_spawn` calls `cancel_in_flight()` which sets a cancel event but does NOT join the previous thread; the old thread still runs its work body. Under rapid re-trigger, threads pile up. |
| THR-12| `tool_panel/_footer.py:337-361, 387-398`                  | `_slow_kill` and `_swap_in_real_widget` both inline `self.query(".slow-placeholder").remove()`; asymmetric divergence risk if either path is modified. |
| THR-14| `session_manager.py:308-312`                               | `_NotifyListener._handle`: generic `Exception` from `_on_event` dispatch is logged at `WARNING` with full traceback on every connection; should be `debug` for clean-shutdown `RuntimeError`, `WARNING` only for unexpected errors. |

## 2. Fix

### THR-1 — flip the guard (tools_overlay.py)

**Problem:** `_rebuild` clears `_rebuild_in_flight` at its very first line (`:509`), so the guard in `_update_staleness_pip` is always False by the time the next tick fires.

**Fix:** Delete `self._rebuild_in_flight = False` at `tools_overlay.py:509`. After the `asyncio.create_task(...)` call at line 484–486, add a done-callback that resets the flag:

```python
# tools_overlay.py, inside _update_staleness_pip, replacing lines 482-486:
if not self._rebuild_in_flight:
    self._rebuild_in_flight = True
    self._rebuild_task = asyncio.create_task(
        self._rebuild(), name="tools_overlay.rebuild"
    )
    self._rebuild_task.add_done_callback(
        lambda _: setattr(self, "_rebuild_in_flight", False)
    )
```

`add_done_callback` fires even on cancellation, so the flag is always cleared. The `self._rebuild_in_flight = False` at `_rebuild`'s prologue (`:509`) must be deleted — it is the sole change to `_rebuild`.

**Callers of `_rebuild` (all non-guard paths, must remain safe):**
- `on_mount` (`:429`) — calls `await self._rebuild()` directly; no guard applies; OK.
- `_auto_refresh` (`:500`) — calls `await self._rebuild()` directly; no guard applies; OK.
- `_filter_entries`, `on_key`, `_on_sort`, `call_after_refresh` (`:695, :802, :809, :826, :897`) — all `await self._rebuild()` directly; no guard applies; OK.
- Only `_update_staleness_pip` (`:482-486`) uses the guarded `create_task` path.

### THR-2 — marshal all cache writes to event loop (overlays/config.py)

**Problem:** Two `@work(thread=True)` / bare-thread functions write to `self._provider_list_cache` and `self._model_cache` from the worker thread:
- `_prefetch_all_providers` (`:460, :470, :471`): direct attribute assignment on the worker.
- `_fetch_provider_models` (`:482`): `self._model_cache[provider] = ids` on the caller's thread (this method is invoked via `run_worker(thread=True)` per its docstring at `:474`).

**Fix:** Introduce two event-loop-only methods:

```python
# overlays/config.py — new methods, event-loop only:

def _install_prefetch(
    self,
    providers: list[dict],
    models: dict[str, list],
) -> None:
    """Apply full prefetch results to cache. Must run on the event loop.
    Sets _model_prefetch_done = True unconditionally (called only from
    _prefetch_all_providers on success).
    """
    self._provider_list_cache = providers
    self._model_cache.update(models)
    self._model_prefetch_done = True

def _install_model_cache_entry(self, provider: str, ids: list) -> None:
    """Install a single provider's model list into cache. Event-loop only.
    Does NOT touch _provider_list_cache or _model_prefetch_done.
    """
    self._model_cache[provider] = ids
```

Rewrite `_prefetch_all_providers` to accumulate into locals, then call:
```python
# overlays/config.py:_prefetch_all_providers — final lines of try block:
self.app.call_from_thread(self._install_prefetch, providers, local_models)
```
Remove all direct assignments to `self._provider_list_cache`, `self._model_cache[slug]`, and `self._model_prefetch_done` from the worker body. The worker accumulates into `local_models: dict` then hands off.

Rewrite `_fetch_provider_models` (`:478-485`) so the `self._model_cache[provider] = ids` assignment (`:482`) routes through the event loop:

```python
# overlays/config.py:_fetch_provider_models — replace lines 482-485:
self.app.call_from_thread(self._install_model_cache_entry, provider, ids)
if self._browsed_provider == provider:
    self.app.call_from_thread(self._populate_model_list, provider, current_model)
```

Note: `_install_model_cache_entry` must be dispatched before `_populate_model_list` so the model list is fresh when the UI repopulates. Both are `call_from_thread` calls; Textual guarantees they execute on the event loop in submission order.

**Signatures summary:**
- `_install_prefetch(self, providers: list[dict], models: dict[str, list]) -> None`
- `_install_model_cache_entry(self, provider: str, ids: list) -> None`

### THR-3 — add SessionsService.teardown (services/sessions.py)

**Problem:** `SessionsService` (`services/sessions.py:18`) has no `teardown()` method. `app.py:1093-1107` already iterates registered services and calls `teardown()`, so the hook exists — it just needs implementation.

**Fix:** Add to `SessionsService`:

```python
# services/sessions.py — add inside SessionsService:
def teardown(self) -> None:
    """Stop notify listener on app exit. Called by AppService teardown loop."""
    if self.app._notify_listener is not None:
        try:
            self.app._notify_listener.stop()
        except Exception:  # il-ex-1-exempt: best-effort teardown
            pass
        self.app._notify_listener = None
```

No changes to `app.py` or `on_unmount` — the teardown loop at `app.py:1093-1107` already handles this.

### THR-4 — bounded acceptor (session_manager.py)

**Problem:** `_NotifyListener._run` (`:281`) does `threading.Thread(target=self._handle, args=(conn,), daemon=True).start()` for every accepted connection. Under bursts, threads pile up unboundedly.

**Fix:** Replace the per-connection `Thread.start()` with a class-level `ThreadPoolExecutor`:

Add `from concurrent.futures import ThreadPoolExecutor` to the module-level imports of `session_manager.py`. Then inside `_NotifyListener.__init__`:
```python
self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="notify-")
```

Replace line 281 with:
```python
self._executor.submit(self._handle, conn)
```

Extend the existing `_NotifyListener.stop()` (`:257-264`) by appending executor shutdown. The existing body is:
```python
def stop(self) -> None:
    self._stop_event.set()
    with self._lock:
        if self._sock:
            try:
                self._sock.close()
            except OSError:  # il-ex-1-exempt: swallow
                pass
```
After the `with self._lock` block, add:
```python
    self._executor.shutdown(wait=False)
```
`wait=False` avoids blocking `stop()` on in-flight handlers; they are daemon threads and will be reaped on process exit.

`_handle` reads one JSON line per connection; each call completes in sub-millisecond time. A cap of 4 concurrent handlers is safe for the actual workload.

### THR-7 — `Lock` instead of `RLock` (services/tools.py)

**Problem:** `self._state_lock = threading.RLock()` at `services/tools.py:252`. The `_set_view_state` docstring explicitly states re-entry is rejected by a `threading.local()` depth guard (`:263-265`). `RLock` allows re-entry silently and would mask a programming error if the depth guard were removed. `Lock` makes re-entry surface as a deadlock in tests (loud, detectable).

**Fix:** Change `services/tools.py:252`:
```python
self._state_lock = threading.Lock()
```
Update the docstring on `_set_view_state` (`:259`) from `Thread-safe via RLock` to `Thread-safe via Lock`. No logic change — the depth guard still fires first on same-thread re-entry.

### THR-8 — demote shutdown-race noise (tool_panel/_footer.py)

**Problem:** `_render_in_worker` (`:381-385`) catches all `Exception` with `_log.exception`, so a normal-shutdown `RuntimeError` from `call_from_thread` (event loop gone) appears in the log as an ERROR on every clean exit.

**Fix (two parts):**

**Part 1 — extract for testability.** Extract the try/except block at `_footer.py:381-385` into a new `BodyPane` method `_do_swap_from_thread(self, widget: Widget) -> None`. `_render_in_worker` becomes:
```python
        if not self.is_mounted:
            _log.debug("_render_in_worker: BodyPane unmounted before call_from_thread; skipping")
            self._slow_worker_active = False
            return
        self._do_swap_from_thread(widget)
```

**Part 2 — split the except clause** inside `_do_swap_from_thread`:
```python
# tool_panel/_footer.py — new method on BodyPane:
def _do_swap_from_thread(self, widget: Widget) -> None:
    """Marshal widget swap to event loop. Called from @work thread."""
    try:
        self.app.call_from_thread(self._swap_in_real_widget, widget)
    except RuntimeError:
        # Expected during shutdown when event loop is gone.
        _log.debug("_do_swap_from_thread: call_from_thread rejected (shutdown race); resetting flag")
        self._slow_worker_active = False
    except Exception:
        _log.exception("_do_swap_from_thread: call_from_thread failed; resetting slow-worker flag")
        self._slow_worker_active = False
```

**Signature:** `def _do_swap_from_thread(self, widget: Widget) -> None`

### THR-9 — delete ghost timers (widgets/anim_config_panel.py)

**Problem:** Two `self.app.set_timer(N, lambda: None)` calls at `anim_config_panel.py:567` and `:785`. They schedule a no-op timer with no side effects. Confirmed dead by `grep -rn "set_timer.*lambda.*None" hermes_cli/` — no other code depends on the timer handle or its firing.

**Fix:** Delete both lines entirely:
- Delete `anim_config_panel.py:567`: `self.app.set_timer(2.0, lambda: None)  # type: ignore[attr-defined]`
- Delete `anim_config_panel.py:785`: `self.app.set_timer(5.0, lambda: None)  # type: ignore[attr-defined]`

### THR-10 — join thread in stop (media_player.py)

**Problem:** `MpvPoller.stop()` (`:230-231`) sets the stop event but never calls `join`, so the caller cannot know when the polling thread has exited. This can cause use-after-free of the `mpv` handle if the app tears down while the thread is still in `_poll_once`.

**Fix:** Replace `stop()`:

```python
# media_player.py:230-231 — replace stop():
def stop(self) -> None:
    self._stop_event.set()
    if self._thread is not None:
        self._thread.join(timeout=0.5)
        # Do not raise on timeout — thread is daemon and will be reaped at process exit.
        self._thread = None
```

### THR-11 — bound clipboard probe concurrency (services/clipboard.py)

**Problem:** `_spawn` (`:56-84`) calls `cancel_in_flight()` which sets the cancel event but does NOT join the in-flight thread. The previous thread's `_run` body continues executing (only the `_maybe_dispatch` callback is suppressed). Under rapid re-trigger (e.g. repeated paste-shortcut presses), threads pile up.

**Fix:** In `_spawn`, after `cancel_in_flight()`, join the previous thread with a short timeout before spawning a new one:

```python
# services/clipboard.py:_spawn — after cancel_in_flight(), before creating new thread:
old_thread = self._in_flight
if old_thread is not None and old_thread.is_alive():
    old_thread.join(timeout=0.1)
    # If still alive after 0.1s, log and proceed — it will be reaped as daemon.
    if old_thread.is_alive():
        _log.debug("ClipboardService: previous probe still running after 0.1s; proceeding")
```

This bounds thread pile-up: at most one previous thread can be alive (join evicts it or logs). No counter needed — the existing single-`_in_flight` design already ensures at most one new thread per call.

### THR-12 — extract `_clear_slow_placeholder` helper (tool_panel/_footer.py)

**Problem:** `_slow_kill` (`:360`) and `_swap_in_real_widget` (`:394`) both inline `self.query(".slow-placeholder").remove()`. If the CSS class name or query logic changes, both must be updated in sync — divergence risk.

**Fix:** Add to `BodyPane`:

```python
# tool_panel/_footer.py — add inside BodyPane, called by both _slow_kill and _swap_in_real_widget:
def _clear_slow_placeholder(self) -> None:
    """Remove all slow-render placeholder widgets. Event-loop only."""
    self.query(".slow-placeholder").remove()
```

Replace the two inline `.remove()` calls:
- `_slow_kill:360`: replace `self.query(".slow-placeholder").remove()` with `self._clear_slow_placeholder()`
- `_swap_in_real_widget:394`: replace `self.query(".slow-placeholder").remove()` with `self._clear_slow_placeholder()`

No `is_mounted` guard needed inside `_clear_slow_placeholder` — both call sites already guard or run on the event loop where `is_mounted` is reliable. `query(".slow-placeholder")` returns an empty `QuerySet` (not a `NoMatches` exception) when no nodes match; `QuerySet.remove()` on an empty set is a no-op, so the helper is always safe to call.

### THR-14 — demote on_event dispatch noise (session_manager.py)

**Problem:** `_NotifyListener._handle` (`:308-312`): a bare `except Exception` logs at `WARNING` for any error from `_on_event`. During shutdown, `_on_event` calls `self.app.call_from_thread(...)` which raises `RuntimeError` when the event loop is gone. This produces a WARNING on every clean exit.

**Fix:** Split the except clause at `session_manager.py:308-312`:

```python
# session_manager.py:_NotifyListener._handle — replace lines 308-312:
                except RuntimeError:
                    # Expected during shutdown (call_from_thread with no active loop).
                    logger.debug(
                        "_NotifyListener._handle: on_event raised RuntimeError (shutdown race)"
                    )
                except Exception:
                    logger.warning(
                        "_NotifyListener._handle: on_event dispatch raised",
                        exc_info=True,
                    )
```

## 3. Scope (in)

9 files, ~175 LOC delta (THR-2 adds two helpers instead of one). Targeted test file: `tests/tui/test_thread_state_discipline.py`.

Files touched:
1. `hermes_cli/tui/tools_overlay.py`
2. `hermes_cli/tui/overlays/config.py`
3. `hermes_cli/tui/services/sessions.py`
4. `hermes_cli/tui/session_manager.py`
5. `hermes_cli/tui/services/tools.py`
6. `hermes_cli/tui/tool_panel/_footer.py`
7. `hermes_cli/tui/widgets/anim_config_panel.py`
8. `hermes_cli/tui/media_player.py`
9. `hermes_cli/tui/services/clipboard.py`

## 4. Implementation order

Apply in this order to avoid broken intermediate states:

1. **THR-9** — delete ghost timers (safe, no dependencies).
2. **THR-7** — swap `RLock` → `Lock` in `services/tools.py` (self-contained).
3. **THR-12** — extract `_clear_slow_placeholder` (refactor only, no behavior change).
4. **THR-8** — demote `call_from_thread` exception in `_footer.py` (depends on THR-12 being stable).
5. **THR-14** — demote `on_event` exception in `session_manager.py` (self-contained).
6. **THR-10** — add `join` to `MpvPoller.stop()` (self-contained).
7. **THR-11** — add join in `_spawn` in `clipboard.py` (self-contained).
8. **THR-4** — add `ThreadPoolExecutor` to `_NotifyListener` (depends on stop() shape being final).
9. **THR-3** — add `SessionsService.teardown()` (depends on THR-4 so stop() is safe to call).
10. **THR-2** — add `_install_prefetch` and marshal writes (requires `_fetch_provider_models` and `_prefetch_all_providers` both updated atomically).
11. **THR-1** — flip `_rebuild_in_flight` guard last, after all other fixes are stable, since it changes async task creation semantics and the done-callback interacts with test event loops.

## 5. Tests

All tests go in `tests/tui/test_thread_state_discipline.py`.

- **E1** — `TestRebuildGuard`: create a minimal stub object with `_rebuild_in_flight = False`, `_filtered = [{"name": "x", "dur_ms": None}]`, `_snapshot_ts = time.monotonic()`, `_turn_total_s = 0.0`, `_sort_mode = 0`, `_spinner_frame = 0`, and `query_one = MagicMock(return_value=MagicMock())` (to avoid DOM dependency). Patch `asyncio.create_task` (in `tools_overlay` module) to return a `MagicMock()` whose `add_done_callback` captures the passed callback. Call `_update_staleness_pip` twice on the stub. Assert `create_task` called exactly once. Invoke the captured callback manually with a sentinel argument; assert `_rebuild_in_flight` is `False`.
- **E2a** — `TestPrefetchMarshallingFull`: call `_prefetch_all_providers` body directly (as a plain function, bypassing `@work`); mock `list_available_providers` and `provider_model_ids`; patch `self.app.call_from_thread` as a `MagicMock`. Assert: (1) `_provider_list_cache` is NOT assigned on `self` during the call; (2) `call_from_thread` was called with `self._install_prefetch` as first arg.
- **E2b** — `TestPrefetchMarshallingEntry`: call `_fetch_provider_models` body directly; mock `provider_model_ids`; patch `self.app.call_from_thread`. Assert: (1) `_model_cache` is NOT mutated on `self` during the call; (2) `call_from_thread` called with `self._install_model_cache_entry` as first arg. For the branch where `_browsed_provider == provider`, assert `call_from_thread` called a second time with `self._populate_model_list`.
- **E3** — `TestSessionsTeardown`: instantiate `SessionsService` with a mock app; set `app._notify_listener` to a mock; call `svc.teardown()`; assert `app._notify_listener.stop()` was called and `app._notify_listener` is set to `None`.
- **E4** — `TestNotifyListenerExecutor`: use AST to assert `session_manager._NotifyListener._run` contains a call to `self._executor.submit` rather than `threading.Thread(...).start()`.
- **E5** — `TestStateLockType`: instantiate `ToolsService` (or read `services/tools.py` AST); assert `_state_lock` is assigned `threading.Lock()` not `threading.RLock()`.
- **E6** — `TestShutdownRaceDebug`: the fix requires extracting the `call_from_thread` try/except block in `_render_in_worker` into a named helper `_do_swap_from_thread(self, widget)` (production change: `_render_in_worker` calls `self._do_swap_from_thread(widget)` instead of the inline try/except). Tests then call `_do_swap_from_thread` directly on a stub `BodyPane` with `app.call_from_thread = MagicMock(side_effect=RuntimeError("no loop"))` and `_slow_worker_active = True`. Assert: `_log.debug` called once, `_log.exception` not called, `_slow_worker_active` is `False`. (Textual's `@work` decorator does not expose `.__wrapped__`; extracting the logic is the correct testability pattern per project conventions.)
- **E7** — `TestNoGhostTimers`: AST-parse `widgets/anim_config_panel.py`; assert zero `Call` nodes matching `set_timer` with a `lambda` argument that has an empty body.
- **E8** — `TestMpvPollerJoin`: start a `MpvPoller` with a mock mpv object; call `stop()`; assert `_thread` is None afterwards (join consumed it). Use a thread that sleeps briefly to confirm join was awaited.
- **E9** — `TestClipboardJoin`: call `_spawn` twice in rapid succession with a slow `work` callable; assert only one thread is alive after the second `_spawn` completes (the first was joined or is no longer `_in_flight`).
- **E10** — `TestClearSlowPlaceholder`: assert `BodyPane._clear_slow_placeholder` exists; use AST to assert `_slow_kill` and `_swap_in_real_widget` both call `self._clear_slow_placeholder()` rather than inlining the query.

## 6. Invariant gate

`TestILTHR1` (AST, in `tests/tui/test_invariants.py`):

1. `session_manager.py` — no `threading.Thread(...).start()` in `_NotifyListener._run` (must use executor `submit`).
2. `services/tools.py` — no `threading.RLock()` anywhere in the file.
3. `widgets/anim_config_panel.py` — no `set_timer` call with a `lambda: None` argument.
4. `overlays/config.py` — no direct assignment `self._provider_list_cache = ...` or `self._model_cache[...] = ...` inside `_prefetch_all_providers` or `_fetch_provider_models` function bodies (AST: check for `Assign`/`Subscript` targets on `self._provider_list_cache` or `self._model_cache`; `_model_cache.update(...)` calls are also banned since the helper `_install_prefetch` owns that).

## 7. Risks

- **THR-4**: `ThreadPoolExecutor(max_workers=4)` caps concurrent connection handlers. `_handle` reads one JSON line and exits; latency is sub-millisecond. Cap of 4 is safe. If more than 4 connections arrive simultaneously (pathological), they queue in the executor rather than dropping.
- **THR-7**: switching `RLock` → `Lock` means any accidental re-entrant call to `_set_view_state` on the same thread will deadlock rather than silently re-enter. The existing depth guard (`:263-265`) catches re-entry before acquiring the lock; test code must not bypass this guard.
- **THR-10**: `join(timeout=0.5)` blocks the caller for up to 0.5 s on stop. `MpvPoller.stop()` is called from `on_unmount` which is on the event loop — 0.5 s is acceptable for teardown but should not be increased.
- **THR-11**: joining the previous clipboard probe for 0.1 s may add latency on rapid re-trigger. Probes are user-initiated (paste shortcut); sub-100ms stall is imperceptible.

## 8. Acceptance

- All 11 tests (E1, E2a, E2b, E3–E10) pass.
- `TestILTHR1` invariant gate (4 assertions) passes.
- After landing: no stale `~/sessions/<id>/notify.sock` files survive normal app exit (verified by running the app, exiting cleanly, and checking `ls ~/sessions/*/notify.sock`).
- No ERROR-level log lines from `_render_in_worker` or `_NotifyListener._handle` during a clean app exit.
