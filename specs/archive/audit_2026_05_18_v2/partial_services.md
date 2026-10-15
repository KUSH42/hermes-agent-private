# AUD3 services-layer audit — partial_services.md

**HEAD:** fc7975c38
**Scope:** `hermes_cli/tui/services/*` (excl. tools.py / plan_sync.py / feedback.py) + `io_boundary.py` / `workspace_tracker.py` / `desktop_notify.py` / `perf.py` / `osc52.py` / `osc8.py` / `_osc_writer.py` / `env.py`.
**Date:** 2026-05-18

Recent AUD2/AUD3 closed M-AS-1, M-AS-5..7, M-AS-9, M-AS-11..12, TSF-4/5/6, SVC4-9..12, SVC5-2/12/14, THR2-3/6/7, H-AS-5, M-ST-12/14, H-ST-3/4 in this surface; findings below are residual.

---

## HIGH

### H-SV-1 — `BrowseService._mount_minimap_default_compat` never awaits async `mount()`

**Location:** `hermes_cli/tui/services/browse.py:105-114`
**Problem:** `output.mount(_BM())` returns a coroutine in Textual 8.x; the shim returns synchronously, dropping the coroutine. Compat-shim tests that call this path see *no* mount; production callers that landed on this name silently no-op.
**Fix:** Remove the shim (no production caller per `grep _mount_minimap_default_compat`) OR convert to `async def` and have callers `await` it. Add a deprecation log if kept for one release.
**Test:** `test_browse_minimap_compat_shim_warns`: call the shim, assert either a coroutine warning is logged or the method is no longer defined.

### H-SV-2 — `BashService.kill()` races with worker resetting `self._proc`

**Location:** `hermes_cli/tui/services/bash_service.py:57-97` (kill); `bash_service.py:159-161` (worker finally clears `_proc`)
**Problem:** `kill()` runs on the event loop; the worker's `finally: self._proc = None` runs on the worker thread without marshalling. After SIGTERM is sent in `kill()`, between `proc.wait(timeout=2.0)` returning normally and the worker clearing `_proc`, a new `BashService.run()` could re-Popen and the late `proc.kill = None` write nukes the new proc handle. Even more dangerous: the captured `proc.pid` may be reused by the OS by the time we reach `os.killpg(pgid, SIGKILL)`. The `_running` reset is correctly marshaled (TSF-4) but `self._proc = None` is not.
**Fix:** Marshal the worker's `self._proc = None` clear via `safe_call_from_thread(self.app, self._clear_proc)` in the worker `finally` (mirror `_clear_running`). Keep `kill()`'s local `proc` reference for the duration of escalation so a concurrent overwrite cannot null it.
**Test:** `test_bash_kill_proc_clear_marshalled`: with worker finished but before main loop drained, assert `self._proc` is still set; pump events; assert cleared. Plus `test_bash_kill_uses_local_proc_ref` patching `os.killpg` to assert called with the captured `proc.pid` even after worker null-writes `_proc`.

### H-SV-3 — `ClipboardService._spawn` does not guard executor-shutdown `RuntimeError`

**Location:** `hermes_cli/tui/services/clipboard.py:111-148`
**Problem:** After `teardown()` → `close()` (`_probe_executor.shutdown(wait=False)`), a late `probe()` / `extract()` call hits `self._probe_executor.submit(_run)` which raises `RuntimeError("cannot schedule new futures after shutdown")`. The exception leaks out of the event-loop handler. `read_text` (`L76`) has the same bug on `_executor`.
**Fix:** Wrap both `submit()` calls in `try / except RuntimeError as exc: _log.debug("clipboard.probe: executor shut down; dropping call", exc_info=True); return`. Set a `self._closed` flag in `close()` so callers can `return early` if needed (cheap fast-path).
**Test:** `test_clipboard_probe_after_shutdown_no_raise`: call `svc.close()`, then `svc.probe(cb)`; assert no raise and `cb` not invoked.

---

## MEDIUM

### M-SV-1 — `LifecycleService.fire()` reentrancy guard `_firing` is dead code

**Location:** `hermes_cli/tui/services/lifecycle_hooks.py:87` (declared) — never read or written in `fire()`.
**Problem:** Comment claims "reentrancy guard — snapshot on entry" but `fire()` never adds/removes from `_firing`. A callback that calls `app.hooks.fire(<same transition>)` recurses, snapshots a partial list, and may re-fire already-completed handlers (e.g. `lc_desktop_notify` runs twice). Empirically rare but the documented protection is absent.
**Fix:** Either delete the `_firing` field + the misleading docstring, OR add `if transition in self._firing: return` at function entry, push/pop around the iteration.
**Test:** `test_lifecycle_hooks_no_reentrant_fire`: register a callback that re-fires the same transition; assert the second fire is a no-op (or, if you prefer, that all callbacks still run exactly once).

### M-SV-2 — `TEARDOWN_ORDER` has no parity gate vs registered services

**Location:** `hermes_cli/tui/services/lifecycle_hooks.py:60-76`
**Problem:** Comment says "iterate directly; feedback MUST be last" — but a new `_svc_*` attribute can be added to `HermesApp` and its `teardown()` will simply never run. There is no test that enumerates `HermesApp.__init__`-registered services against `TEARDOWN_ORDER`. Sessions/bash/sub-agent recent additions suggest drift.
**Fix:** Add `test_teardown_order_covers_all_svc` invariant in `test_invariants.py` that walks `HermesApp.__init__` AST (or instance attrs after start) for `_svc_*` names and asserts each appears in `TEARDOWN_ORDER` exactly once (with `feedback` last).
**Test:** as above.

### M-SV-3 — `ThemeService.refresh_skin_consumers` releases the lock before invoking callbacks

**Location:** `hermes_cli/tui/services/theme.py:129-146`
**Problem:** Snapshot is taken under `_skin_consumers_lock`; callbacks are invoked outside the lock; on per-callback failure we re-acquire the lock and `remove(entry)`. If between snapshot and the failed callback a concurrent `unregister_skin_consumer(cb)` ran, the entry has already been removed and we catch `ValueError`. Documented. BUT: a `register_skin_consumer(cb_new)` between snapshot and dispatch will not affect this fire, which is correct, but if a callback re-enters `register_skin_consumer` from inside its body, it appends a new entry that the current fire will not invoke — confusing. There is no documented contract here.
**Fix:** Add a docstring sentence: "Callbacks must NOT call register_skin_consumer reentrantly; new registrations are invoked on the next refresh, not this one." Optionally enforce with an assertion (skip if it complicates tests).
**Test:** `test_skin_consumer_no_reentrant_fire`: callback that calls `register_skin_consumer(noop)` — assert `noop` is NOT invoked during this `refresh_skin_consumers()` cycle.

### M-SV-4 — `desktop_notify._last_fired` module global has no thread-safety contract documented

**Location:** `hermes_cli/tui/desktop_notify.py:43-86`
**Problem:** `notify()` mutates `_last_fired` (insert + sweep + cap-trim). The only documented caller is `lc_desktop_notify` (event loop), but `notify` is a public module function with no thread guard. If a future caller fires from a worker (notification on a completed io_boundary task is tempting), the dict races silently.
**Fix:** Either add a `threading.Lock` around the mutation block, or add an assertion `assert threading.current_thread() is threading.main_thread()` + docstring note "event-loop only".
**Test:** `test_desktop_notify_main_thread_only`: invoke `notify(...)` from a worker thread; assert it raises (if assertion) or behaves correctly (if locked).

### M-SV-5 — `commands.try_auto_title` worker not bounded to one in-flight

**Location:** `hermes_cli/tui/services/commands.py:813-853`
**Problem:** `app.run_worker(_save_title_fn, thread=True)` is dispatched with no `exclusive=True` / `group=...`. The `app._auto_title_done = True` after `run_worker` is on the event loop but the worker is already running. A second `lc_auto_title` firing before `_auto_title_done` is observed by the hook (e.g. two rapid turn-end-success fires) would spawn two parallel sqlite writes to `set_title_if_unset`. The DB call is idempotent (`_if_unset`) so the data damage is small, but two threads racing on the same sqlite connection is a real DB error.
**Fix:** Pass `group="auto_title", exclusive=True` to `run_worker`. Move the `_auto_title_done = True` assignment to BEFORE `run_worker(...)` so the second hook fire short-circuits at the `if not app._auto_title_done` gate (commands.py:312 `lc_auto_title`).
**Test:** `test_try_auto_title_idempotent`: fire `lc_auto_title` twice rapidly; assert only one worker started (mock `run_worker.call_count == 1`).

### M-SV-6 — `SessionsService.create_new_session` outer try/except eats `Popen.terminate` failure silently

**Location:** `hermes_cli/tui/services/sessions.py:344-379`
**Problem:** M-AS-1 wrapper catches `Exception` from the inner `poll_state_until_pid` / `_index_add_session_on_loop` / `on_session_created` block, calls `proc.terminate()`, then re-raises. But the `proc.terminate()` is in a bare `try / except OSError`. If `terminate()` raises something other than OSError (e.g. `AttributeError` if `proc` was overwritten), the original exception is masked by the new one — `raise` then re-raises the proc.terminate failure, not the worker logic failure.
**Fix:** Use `raise ... from exc` pattern, or store the original exception explicitly:
```python
except Exception:
    orig = sys.exc_info()
    try: proc.terminate()
    except OSError: pass
    raise
```
Simpler: keep the explicit `raise` and broaden inner except to `except Exception: ...  # log only`.
**Test:** `test_create_new_session_preserves_inner_exception`: patch `poll_state_until_pid` to raise `RuntimeError("inner")`, patch `proc.terminate` to raise `AttributeError("outer")`; assert the propagated exception is the inner RuntimeError (or, if you keep current semantics, document that masking is acceptable).

### M-SV-7 — `WatchersService.teardown` swallows `Exception` with `pass` and no log

**Location:** `hermes_cli/tui/services/watchers.py:38-45`
**Problem:** `except Exception: pass` with `# il-ex-1-exempt` comment but the comment says "replaced below" — there is no replacement; the line below is just `self._git_poll_h = None`. No log. Violates CLAUDE.md rule "every except must re-raise, log with exc_info=True, or have an explicit comment explaining why swallow is correct" — the comment doesn't explain swallow correctness.
**Fix:** Replace with `_log.debug("WatchersService.teardown: git_poll_h.stop failed", exc_info=True)` then `pass`.
**Test:** `test_watchers_teardown_logs_timer_stop_failure`: patch `_git_poll_h.stop` to raise; assert `_log.debug` called with `exc_info`.

### M-SV-8 — `ThemeService` flash timers (`_flash_timer`, `_error_clear_timer`) declared but never assigned anywhere in this service

**Location:** `hermes_cli/tui/services/theme.py:165-188`
**Problem:** `__init__` sets `self._flash_timer = None` and `self._error_clear_timer = None`. `teardown()` iterates them and calls `tok.stop()`. But `grep _flash_timer` / `grep _error_clear_timer` in `theme.py` shows no assignment site that ever sets them to a non-None timer — they appear to be dead state migrated from `_app_theme.py`. The teardown loop is exercising a contract that never holds.
**Fix:** Remove `_flash_timer` and `_error_clear_timer` from `__init__` and `teardown`. Keep `_auto_clear_token` (which IS assigned in `set_status_error`).
**Test:** `test_theme_service_no_dead_timer_state`: assert these attributes don't exist on a fresh `ThemeService` (or skip if you prefer leaving the stubs).

### M-SV-9 — `io_boundary.cancel_all` `time.sleep(0.3)` blocks event loop during teardown

**Location:** `hermes_cli/tui/io_boundary.py:567-584`
**Problem:** Comment acknowledges "acceptable because cancel_all is only called from on_unmount when the TUI is shutting down". But the 300ms block is non-trivial; if a child process is hung in uninterruptible sleep, the sleep still runs even though no SIGTERM will land in time. Also, the `time.sleep` is unconditional once `killed > 0`; if all PIDs respond to SIGTERM in <50ms, we still wait 300ms.
**Fix:** Use polling loop: `for _ in range(30): if all(_is_dead(pid) for pid in pids): break; time.sleep(0.01)`. Shaves ~280ms in the common case.
**Test:** `test_cancel_all_skips_sleep_when_pids_die_fast`: mock pids that die immediately; assert `time.sleep` not called or called with negligible total time.

### M-SV-10 — `WorkspaceTracker._session_meta` LRU semantics are insertion-order, not recency

**Location:** `hermes_cli/tui/workspace_tracker.py:113`, `:142-144`, `:203-205`
**Problem:** `_session_meta` is an `OrderedDict` capped at `_MAX_SESSION_META=512` via `popitem(last=False)`. The "LRU" comment in `_analyze_complexity_cached` does not apply here. `record_write` re-inserts the path (which appends to the end if new, or stays in place if existing). On overflow, the oldest INSERTION is evicted — even if it was just written to. A long-lived session that wrote `foo.py` first and re-writes it 1000 times will see `foo.py` evicted when 512 newer paths are touched, losing the cumulative `session_added` / `session_removed` counts.
**Fix:** Either rename to make the FIFO contract clear ("cap by insertion order, oldest paths drop"), or call `self._session_meta.move_to_end(path)` after every `record_write` / `set_complexity` so recency is honoured.
**Test:** `test_workspace_session_meta_lru`: write to `path_a`, fill cap with new paths, write to `path_a` again, fill again; assert `path_a` survives.

---

## LOW

### L-SV-1 — `ClipboardService._executor` and `_probe_executor` both max_workers=1 — second-paste queueing not documented

**Location:** `hermes_cli/tui/services/clipboard.py:43-47`
**Problem:** Two single-worker executors means rapid paste → paste creates a queue, not a cancellation. The `_paste_gen` discriminator in `context_menu.py:362` handles staleness, but the second worker still runs `pyperclip.paste()` to completion before discovering it's stale.
**Fix:** Add docstring sentence: "Rapid sequential pastes serialise on _executor; use _paste_gen in callers for stale-result detection."
**Test:** none (documentation only).

### L-SV-2 — `osc52.write` mutates module-global `_last_truncate_warn_at` without lock

**Location:** `hermes_cli/tui/osc52.py:74-82`
**Problem:** `_last_truncate_warn_at` is a module global mutated without `threading.Lock`. `osc52.write` is called from `ThemeService.copy_text_with_hint` via `app._write_osc`. The Spec 38 driver path serialises through the WriterThread, so likely event-loop-only — but `write_osc` is module-level and callable from any thread.
**Fix:** Either add a `threading.Lock` (cheap), or document "event-loop only" in the docstring.
**Test:** none required (race is benign — at worst two threads each log once within 30s).

### L-SV-3 — `osc8._get_cwd_cached` invalidated only by explicit `_invalidate_cwd_cache()` call

**Location:** `hermes_cli/tui/osc8.py:36-48`
**Problem:** `lru_cache(maxsize=1)` keyed on no arguments. If user changes cwd via shell-passthrough `cd` (BashService updates `_bash_cwd` and `app.status_cwd` but does NOT call `osc8._invalidate_cwd_cache`), OSC 8 hyperlinks continue using the stale cwd. Real user-visible bug for relative paths after `cd`.
**Fix:** Add `from hermes_cli.tui import osc8 as _osc8; _osc8._invalidate_cwd_cache()` in `BashService._finalize` when `new_cwd` is truthy (bash_service.py:186-188).
**Test:** `test_bash_cwd_change_invalidates_osc8_cache`: simulate cwd update via `BashService._finalize`; assert `_get_cwd_cached.cache_info().currsize == 0` afterwards.

### L-SV-4 — `IOService.get_working_directory` swallows broad `Exception` on Path.resolve

**Location:** `hermes_cli/tui/services/io.py:404-415`
**Problem:** Catches `Exception`, logs `debug`, returns `Path.cwd().resolve()`. The Path.resolve failure modes are narrow (PermissionError, OSError, RuntimeError on symlink loops). Broad swallow is overly tolerant.
**Fix:** Replace with `except (OSError, RuntimeError):` (RuntimeError for symlink loops).
**Test:** `test_io_get_working_directory_propagates_keyboard_interrupt` (negative — confirms a `KeyboardInterrupt` is not swallowed).

### L-SV-5 — `lifecycle_hooks._Registration` is unhashable so `dead` set keys on `id(reg)` — not strictly wrong but undocumented

**Location:** `hermes_cli/tui/services/lifecycle_hooks.py:148-180`
**Problem:** Comment acknowledges this. The `id()` keys are only valid for the lifetime of the `bucket` snapshot — fine. But the prune loop at L178-180 uses `id(r) not in dead` on `self._registrations[transition]` which has NOT been mutated between snapshot and prune unless `register/unregister` ran. If a re-register happened during fire, the new entry may coincidentally share an `id` with a recently-GC'd dead entry (Python reuses `id`s); the new entry would be pruned. Extremely unlikely but theoretically real.
**Fix:** Snapshot the `_Registration` objects' `reg_order` (unique, monotonic) instead of `id`. `dead: set[int] = set()` keyed on `reg.reg_order`; prune `if r.reg_order not in dead`.
**Test:** `test_lifecycle_hooks_id_reuse_safe`: register / GC / register and verify no spurious prune (mocking `id` to collide).

### L-SV-6 — `SessionsService._sessions_enabled` getter re-imports `CLI_CONFIG` on every access

**Location:** `hermes_cli/tui/services/sessions.py:36-45`
**Problem:** Hot-path property called from `init_sessions`, `refresh_session_bar`, `open_new_session_overlay`, `new_worktree_session`, `switch_to_session_by_index`, `switch_to_session`. Each access does `from hermes_cli.config import CLI_CONFIG; CLI_CONFIG.get("sessions", {}).get("enabled", False)`. Import is cheap (cached), but the dict lookup chain runs on every reactive watcher tick if any depends on this.
**Fix:** Cache the value at `init_sessions` time; provide an explicit `set_sessions_enabled` for the override. Or `@functools.cached_property` semantics if the value is meant to be config-immutable per process.
**Test:** none (micro-perf).

### L-SV-7 — `BrowseService.focus_tool_panel` AttributeError catches only `is_attached`, not `app.query`

**Location:** `hermes_cli/tui/services/browse.py:495-512`
**Problem:** `navigable = [w for w in app.query(_TP) if w.is_attached]`. If `app.query` raises (e.g. during tear-down when the DOM is partly unmounted), we leak the exception. The `AttributeError` catch at L501 only covers the `is_attached` access. Action handlers should be defensive.
**Fix:** Broaden the except to `(AttributeError, NoMatches)` or wrap the entire body in `try / except`.
**Test:** `test_focus_tool_panel_during_teardown`: simulate `app.query` raising `NoMatches`; assert no propagation.

### L-SV-8 — `ContextMenuService.dismiss_all_info_overlays` calls `app._sync_workspace_polling_state` directly instead of `app._svc_watchers._sync_workspace_polling_state`

**Location:** `hermes_cli/tui/services/context_menu.py:475`
**Problem:** Inconsistent — the rest of the file uses `self.app._svc_<x>...`. `app._sync_workspace_polling_state` is presumably an alias on `HermesApp`. Direct attribute touching gates the test seam (e.g. unit-mocking `_svc_watchers` would still need to inject an `app._sync_workspace_polling_state` shim).
**Fix:** Replace with `self.app._svc_watchers._sync_workspace_polling_state()`.
**Test:** none (style).

---

## Notes

- `BashService._exec_sync` per-line read loop has no per-line cancel check — accepted (documented at L137; backstop is `BashService.kill`).
- `io_boundary` worker dispatch via `app.run_worker(thread=True, group="io_boundary")` is correct for SVC4-7 cancel parity.
- `safe_call_from_thread` (services/_thread_utils.py) is the canonical worker→loop seam and is correctly used at every site sampled.
- `clipboard.ClipboardService._cancel_lock` guards `_cancel_evt` reassignment (THR2-6) — correct.
- `WatchersService._git_poll_in_flight` flag write+read pairing through `_clear_git_poll_in_flight` marshal (TSF-5) — correct.
- `perf.QueueDepthProbe._drop_count` / `StreamJitterProbe._stall_count` are module-global mutable state but only written from event loop (`_queue_probe.record_drop` is called from `IOService.write_output`, which is itself thread-safe via `safe_call_from_thread`) — no race in practice.

