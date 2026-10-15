# v5 App/services audit — survivors after Spec 30 + LIF3 + EXC-V2

**Date:** 2026-05-15
**Baseline:** HEAD `28028b57b` on `feat/textual-migration`. Spec 30 (SVC4-1..16 + TM-1 TimerHandle) merged at `30b649ae5`; LIF3 + CMPDRIFT at `c65a4add8` / `20d64ea6b`.
**Method:** read-only review of `hermes_cli/tui/app.py`, `services/**`, `io_boundary.py`, `_timer_handle.py`, `session_manager.py`, `theme_manager.py`, `osc52.py`, `_osc_writer.py`, `workspace_tracker.py`, `desktop_notify.py`, `path_search.py`, cross-checked against v4 SVC4-* survivors and the Spec 30 implementation notes.

**Counts:** HIGH=5, MED=8, LOW=4

---

## Findings

### SVC5-1 [HIGH] `ContextMenuService.paste_into_input` calls `app._clipboard_svc.read_text(...)` — both the attribute and the method do not exist; OS-fallback paste raises AttributeError

**Location:** `hermes_cli/tui/services/context_menu.py:367`
**Problem:** The fallback branch fires when `app.clipboard` is empty:
```python
self.app._track_timer(0.05, _show_checking, name="context_menu.checking_hint")
self.app._clipboard_svc.read_text(self._paste_text_into_input)
```

Two distinct breakages on this single line:

1. `app._clipboard_svc` is never defined. The clipboard service is wired as `self._svc_clipboard = TextualClipboardService(self)` at `app.py:661` and only appears under the `_svc_*` naming convention. A repo-wide grep for `_clipboard_svc` returns exactly one hit — this very line.
2. `TextualClipboardService` (clipboard.py) exposes only `probe()`, `extract()`, `cancel_in_flight()`, `teardown()`, `_spawn()`, `_dispatch()`. There is no `read_text` method anywhere in `hermes_cli/`.

So whenever a user hits the context-menu paste with the app clipboard empty (e.g. fresh launch, after Ctrl+L clear, terminal-pasted text that has not yet been mirrored), the call raises `AttributeError: 'HermesApp' object has no attribute '_clipboard_svc'`. The 50 ms "⏳ checking…" hint has already been scheduled via `_track_timer`, so it fires unconditionally — the user sees "checking…", followed by silence and a logged exception. No paste happens.

This survived because the unit tests for paste exercise the `app.clipboard` non-empty branch (the early return at L356) and never reach L367.

**Why it bites:** Context-menu paste is silently broken for the most common case (empty in-app clipboard). The transient checking hint makes the UX worse than a plain no-op — it implies async progress that never completes.
**Fix sketch:** Replace `_clipboard_svc.read_text(callback)` with the actual API. Closest existing surface: route through `safe_run` on `xclip -o`/`pbpaste`, or wire `ClipboardService.read_text` for real (probe → extract pattern). Until either lands, fall back to `self.app._flash_hint("clipboard empty — try in-app copy first", 1.5)` so the user gets a truthful message. AST gate: any `app._*_svc` reference must resolve against an attribute assigned in `HermesApp.__init__`.
**Test sketch:** Mock `app.clipboard = ""`, call `ctx.paste_into_input()`, assert no AttributeError and either a flash message or successful paste.

---

### SVC5-2 [HIGH] `ThemeService.set_status_error` schedules an untracked auto-clear timer whose handle is never stored — collides with the lifecycle-hooks `_status_error_timer`, can clear a newer error

**Location:** `hermes_cli/tui/services/theme.py:422-423`; collides with `services/lifecycle_hooks.py:277-290` and `services/app_hooks.py:109-122`.
**Problem:** Two completely independent code paths schedule a "auto-clear status_error" timer with conflicting semantics:

1. **Lifecycle path (canonical):** When `app.status_error` mutates, `_svc_watchers.on_status_error` fires hook `on_error_set`, which calls `LifecycleService.lc_schedule_error_autoclear(error=...)`. That body cancels any existing `app._status_error_timer` and reassigns it (so subsequent fires are guarded). Fixed 10s autoclear.
2. **Ad-hoc path (theme.py:415-423):**
   ```python
   def set_status_error(self, msg: str, auto_clear_s: float = 0.0) -> None:
       app.status_error = msg                       # ← also fires the lifecycle path
       ...
       if auto_clear_s > 0:
           app._track_timer(auto_clear_s, lambda: setattr(app, "status_error", ""), name="theme.status_error_autoclear")
   ```
   This timer is registered in `_app_timers` (good for unmount sweep) but its `TimerHandle` is **discarded**. No caller can cancel it.

Race: caller does `theme.set_status_error("disk full", auto_clear_s=2.5)`. Two timers now exist — the 2.5s `theme.status_error_autoclear` and the 10s `app._status_error_timer`. The user fixes the error and a new error appears at t=1.5s: `theme.set_status_error("network down", auto_clear_s=10.0)`. The lifecycle path stops the OLD `_status_error_timer` and arms a new 10s one. **But the t=0 "theme" timer still fires at t=2.5s and overwrites `status_error = ""`** — the legitimate "network down" message disappears 1 second after appearing.

Also: `lc_schedule_error_autoclear` is **defined twice** — once in the live `lifecycle_hooks.py` and once in the dead `app_hooks.py` (see SVC5-10). The dead copy uses a different `name=` kwarg (`"hooks.status_error_autoclear"` vs `"lifecycle.status_error_autoclear"`), so an audit log filter on timer names will miss half the events.

**Why it bites:** Status errors set with `auto_clear_s` parameter disappear too early when a new error preempts them. Reproducible by chaining two errors in quick succession.
**Fix sketch:** Either (a) make `set_status_error` route through `lc_schedule_error_autoclear` (one source of truth) and drop the lambda-track-timer line, or (b) store the handle on `theme._auto_clear_timer` and cancel it on the next `set_status_error` call. (a) is cleaner. Delete the dead `lc_schedule_error_autoclear` in `app_hooks.py`.
**Test sketch:** Call `set_status_error("a", auto_clear_s=0.5)`; at t=0.3s call `set_status_error("b", auto_clear_s=10)`; advance clock to t=0.6s; assert `app.status_error == "b"`.

---

### SVC5-3 [HIGH] `app.feedback` (`FeedbackService`) is never torn down — `shutdown()` defined but unreachable; flash on_expire callbacks leak past unmount

**Location:** `hermes_cli/tui/app.py:618` (init), `hermes_cli/tui/app.py:1150-1162` (teardown loop), `services/feedback.py:621-638` (`teardown()`/`shutdown()`).
**Problem:** Spec 30's SVC4-10 explicitly added a service-teardown loop driven by the `_svc_*` naming convention. `FeedbackService` is registered as `self.feedback`, not `self._svc_feedback`:

```python
# app.py:618
self.feedback: FeedbackService = FeedbackService(AppScheduler(self))
```

The hardcoded teardown tuple at `app.py:1150-1154` enumerates:
```
"_svc_bash", "_svc_theme", "_svc_spinner", "_svc_io", "_svc_tools",
"_svc_browse", "_svc_sessions", "_svc_context", "_svc_commands",
"_svc_watchers", "_svc_keys", "_svc_motion", "_svc_clipboard",
"_svc_lifecycle",
```

`self.feedback` is missing entirely. `FeedbackService.teardown()` (which calls `shutdown()`) is therefore never invoked on app unmount.

What this loses: `shutdown()` walks `_active` and fires `state.on_expire(ExpireReason.UNMOUNTED)` for every pending flash. Callers register on_expire callbacks to release `response_queue`s, demote overlays, or post follow-up cleanups. None of those fire on unmount. The active flashes are silently dropped when `_app_timers.clear()` runs, but the on_expire side-effects (which are independent of the timer) are leaked.

This is a regression of SVC4-10 — that finding called out exactly this gap, the fix wired the teardown loop, but the canonical service was given the public name `self.feedback` rather than `self._svc_feedback` and therefore did not appear in the new loop. The `teardown()` method on FeedbackService (added in the same spec) is dead code.

**Why it bites:** Subtle on_expire leaks on every app exit while flashes are pending — usually invisible, but breaks any future feature that needs a callback at app-exit (e.g. "stash last error in session resume blob").
**Fix sketch:** Either (a) rename `self.feedback` → `self._svc_feedback` and keep `self.feedback` as an alias for the public surface (matching `self.tools = self._svc_tools` at `app.py:652`), or (b) extend the teardown loop to walk public-named services too. (a) matches the existing alias convention and is the smaller diff. Add invariant ILTEARDOWN-1: every `FeedbackService`/`AppService` instance assigned on HermesApp must be reachable from the teardown sweep.
**Test sketch:** Instantiate app; flash one channel; trigger `on_unmount`; assert `on_expire` was called with `ExpireReason.UNMOUNTED`.

---

### SVC5-4 [HIGH] `SessionIndex.teardown()` is unreachable — `SessionManager` doesn't expose it, no caller exists; pending debounced writes drop on app exit if scheduled before `_unmounting=True`

**Location:** `hermes_cli/tui/session_manager.py:113-127` (`SessionIndex.teardown`); SessionManager (L187) holds index but has no `teardown` method; no caller in repo.
**Problem:** `SessionIndex` debounces writes via `_track_timer(0.2, self._flush_index, ...)` to coalesce add/remove/update bursts. The debounce is fine in steady state, but on app exit:

1. The 200 ms timer is registered in `app._app_timers`.
2. `on_unmount` sets `_unmounting=True` (app.py:1143), then `cancel_all`, then service teardown loop, then `_app_timers` sweep.
3. The `_app_timers` sweep at app.py:1175-1179 calls `_h.stop()` on each timer. **This kills the pending `_flush_index` callback before it can run.** `SessionIndex._pending_data` still holds the unflushed dict; `_dirty=True`.
4. `SessionIndex.teardown()` (L113) — which would flush `_pending_data` synchronously — is **never invoked**. Grep across the codebase for `index.teardown`, `_session_mgr.teardown`, `SessionManager.teardown` returns zero hits.

Concrete loss: a write that started at t = unmount-100ms (sessions.json mutation just before exit, e.g. `update_active` from the session-switch path) gets dropped. The on-disk file doesn't reflect the in-memory state. Next launch reads stale active-session ID.

Spec 30 / SVC3-4 introduced the synchronous-fallback branch at L92 (`if app is None or getattr(app, "_unmounting", False): self._write_sync(...)`) — that handles writes that arrive AFTER `_unmounting=True` is set. It does NOT handle the gap from "write scheduled before unmount, timer not yet fired".

**Why it bites:** Lost active-session-id update at exit-during-switch is the most likely manifestation. Easy to repro: rapidly switch sessions, then Ctrl+C.
**Fix sketch:** Either (a) call `self._session_mgr.index.teardown()` from `SessionsService.teardown()` (cleanest — service already manages the lifecycle), or (b) flush `_pending_data` in `_app_timers` teardown by checking timer name (fragile). (a) preferred. Also add `SessionManager.teardown()` proxy so external callers don't have to reach into `.index`.
**Test sketch:** Schedule a write via `index.write(data)`; immediately call the service teardown; assert `_pending_data is None` AND `_path.read_text()` matches `data`.

---

### SVC5-5 [HIGH] `osc52.write` bypasses the `_osc_writer.write_osc` driver path — emits direct `os.write` to stdout, racing Textual's WriterThread on every copy

**Location:** `hermes_cli/tui/osc52.py:89` (`os.write(sys.stdout.fileno(), seq.encode("ascii"))`); compare to `osc_progress.py:56,67` which use `write_osc(seq, app=app)`.
**Problem:** Spec 24 SVC3-8 explicitly introduced `_osc_writer.write_osc` to centralise OSC emission through `app._driver.write()` — the WriterThread path serialises against Textual's compositor output. The fix was applied to `osc_progress.py` and `osc8.py`. **`osc52.py` was not migrated.**

`osc52.write()` is called from `services/theme.py:432` synchronously on every Ctrl+C / copy-text action:

```python
sync_outcomes.append(_osc52.write(text))
```

This emits the OSC 52 sequence via `os.write(sys.stdout.fileno(), ...)` while Textual's WriterThread is concurrently writing render bytes to the same fd. Outcomes:
- Most of the time the OSC sequence is short (≤68k bytes) and lands atomically — pipe semantics on Linux guarantee writes ≤PIPE_BUF (4096) are atomic, larger writes can interleave.
- The terminal sees garbled output mid-frame, or worse, the OSC 52 sequence is split such that the terminal interprets the tail as text.
- Symptoms range from "copy silently failed" (terminal saw a corrupted sequence) to visible junk on the screen for one frame.

Why it survived SVC3-8: the spec referenced "OSC driver routing" and migrated the obvious modules but didn't enumerate every OSC producer. `osc52.write` is called from a single site (`theme.py:432`) and the test that backs SVC3-8 only checks `osc_progress`/`osc8`.

**Why it bites:** Sporadic copy corruption during active rendering. Hard to reproduce, easy to dismiss as "terminal flakiness".
**Fix sketch:** Pass the app through `write()` and call `write_osc(seq, app=app)`. Change signature: `def write(text: str, *, app: object = None) -> CopyResult`. Update the one caller in `services/theme.py:432`. Add ILOSC-1 gate: any `os.write(sys.stdout.fileno(), ...)` outside `_osc_writer.py` is a violation.
**Test sketch:** Mock app driver `write`; call `osc52.write("foo", app=app)`; assert driver got the OSC sequence and `os.write` was NOT called.

---

### SVC5-6 [MED] `_NotifyListener.stop()` shuts down executor before `_run` finishes — accepted connections after shutdown leak

**Location:** `hermes_cli/tui/session_manager.py:336-345` (`stop()`), L375 (`self._executor.submit(self._handle, conn)`)
**Problem:** SVC4-3 fixed the bind/listen race and SVC4-11 daemonised the executor workers, but a new race remains in the shutdown path. Sequence:

```
stop():
  _stop_event.set()
  with _lock: _sock.close()    # interrupts accept()
  _executor.shutdown(wait=False)
```

vs `_run()`:
```
while not _stop_event.is_set():
    conn, _ = srv.accept()           # may return AFTER _stop_event is set
    self._executor.submit(self._handle, conn)   # ← RuntimeError if executor shut down
```

There's a small window between `_stop_event.set()` and `_sock.close()`. The accept() that was already blocking now returns (because the close triggered OSError) — but if a real client connected in the millisecond before close, accept() returns a valid conn. The while-condition re-checks `_stop_event.is_set()` only at loop top; the code path is:

```
conn, _ = srv.accept()                 # returns valid conn
self._executor.submit(self._handle, conn)   # executor may already be shutdown
```

`ThreadPoolExecutor.submit` after `shutdown()` raises `RuntimeError: cannot schedule new futures after shutdown`. That exception escapes the worker (no try/except in `_run`), the listener thread dies mid-loop, and `conn` is never closed — leaks a file descriptor.

Also: even if submit succeeds, `_handle` calls `self._on_event` which is `safe_call_from_thread(app, _fn, ev)`. After app exit the `RuntimeError` is swallowed by `safe_call_from_thread`, but the fd of `conn` is leaked because the `conn.close()` in `_handle`'s finally only runs if the worker actually executes.

**Why it bites:** FD leak on shutdown-during-notification-burst. Real-world: agent posts a desktop notification at exit time.
**Fix sketch:** Re-check `_stop_event.is_set()` immediately after accept() returns and close `conn` directly if shutting down. Move `_executor.shutdown()` to after the `_run` thread joins, so submit always sees a live executor. Or wrap submit in `try/except RuntimeError: conn.close()`.
**Test sketch:** Patch `_executor.submit` to raise RuntimeError; deliver one notification mid-stop(); assert `conn.close()` was called.

---

### SVC5-7 [MED] `IOService.consume_output` has no `_unmounting`/`is_mounted` guard — chunks arriving after `on_unmount` race against torn-down panel

**Location:** `hermes_cli/tui/services/io.py:52-150` (`consume_output` body)
**Problem:** The consumer is `@work(exclusive=True)` and runs as a coroutine on the event loop. `app.on_unmount` does NOT cancel this worker explicitly — it relies on Textual's app-shutdown to cancel all workers. Between `_unmounting=True` (app.py:1143) and Textual actually cancelling the worker, several `app._output_queue.get()` await yields can complete, each running:

```python
panel = app._output_panel
panel.record_raw_output(chunk)
panel.live_line.feed(chunk)
...
panel.refresh(layout=True)
panel.scroll_end_if_pinned()
```

All against widgets that may already be torn down. The `NoMatches` catch at L142 handles the common case (panel gone), but the OutputPanel object itself may still be referenced (not yet GC'd) while its child widgets are unmounted. `record_raw_output` / `live_line.feed` can raise `AttributeError` (caught by L148 generic-Exception catch — but logs an `exception` per chunk, polluting the shutdown log).

The cleaner fix is to short-circuit at the top of each iteration:
```python
if getattr(app, "_unmounting", False):
    return
```

This survived because LIF3-* hardening focused on widget-level teardown; the consumer was scoped as Textual-managed, but its body operates on app attributes the lifecycle hooks don't track.

**Why it bites:** Noisy exception log on shutdown when streaming was active; possible AttributeError storm if the agent thread keeps producing.
**Fix sketch:** Add `if app._unmounting: return` at the top of the while loop in `consume_output` (between L61 `while True:` and L62 `try:`).
**Test sketch:** Set `app._unmounting=True`; put 5 chunks on queue; advance event loop one tick; assert no panel methods were called.

---

### SVC5-8 [MED] `theme_manager._watch_loop` bare `call_from_thread` has no `_unmounting` guard — hot-reload can apply against torn-down app

**Location:** `hermes_cli/tui/theme_manager.py:815-822`
**Problem:** The hot-reload watcher thread schedules `_apply_hot_reload_payload` via raw `call_from_thread`:
```python
try:
    self._app.call_from_thread(self._apply_hot_reload_payload, path, css_vars, component_vars)
except RuntimeError:  # il-ex-1-exempt: swallow
    return
```

The RuntimeError catch handles "no running loop" (app exited) but NOT the in-flight case: shutdown begins, `_unmounting=True`, but the loop is still running for a few ticks. `_apply_hot_reload_payload` calls `app.refresh_css()` and walks `refresh_skin_consumers()` — both can race against widget teardown.

Compare to the canonical pattern: `safe_call_from_thread` (services/_thread_utils.py) handles RuntimeError identically but is the documented chokepoint with an ILCFT-1 gate. The theme watcher predates the chokepoint and was missed in the SVC3-2 sweep.

Also: `stop_hot_reload()` (called from `on_unmount` at app.py:1146) joins the thread with a timeout — but the call_from_thread may have been scheduled microseconds before the join completes. The call is queued on the event loop; the loop processes it; the call enters `_apply_hot_reload_payload`; widgets are unmounting. No exception is logged because everything inside `_apply_hot_reload_payload` swallows errors.

**Why it bites:** Latent — only fires if a skin file is mtime-bumped exactly during shutdown. Rare in practice but logs nothing if it does happen.
**Fix sketch:** Replace `self._app.call_from_thread(...)` with `from hermes_cli.tui.services._thread_utils import safe_call_from_thread; safe_call_from_thread(self._app, self._apply_hot_reload_payload, ...)`. Add a `_unmounting` guard at the top of `_apply_hot_reload_payload`.
**Test sketch:** Set `app._unmounting=True`; trigger `_watch_loop` iteration with a changed mtime; assert `refresh_css` was NOT called.

---

### SVC5-9 [MED] `commands.try_auto_title` worker uses bare `app.call_from_thread` — survives ILCFT-1 sweep because @work spawns a fresh worker

**Location:** `hermes_cli/tui/services/commands.py:793-805`
**Problem:**
```python
def _save_title_fn() -> None:
    try:
        updated = _db.set_title_if_unset(_sid, _title)
        if updated:
            app.call_from_thread(setattr, app, "session_label", _title)
    except Exception:
        _log.debug("try_auto_title: db.set_title_if_unset failed", exc_info=True)

try:
    app.run_worker(_save_title_fn, thread=True)
except Exception:
    _log.debug("try_auto_title: run_worker failed", exc_info=True)
```

The `app.call_from_thread(setattr, ...)` call inside the worker body is the v4 HYG4-3 / SVC3-2 pattern that should have been migrated to `safe_call_from_thread`. It still raises on app shutdown — caught by the outer Exception handler, which logs at DEBUG. No data is lost (it's only the auto-title side-effect), but the precedent is fragile.

Note: this DOES have a try/except wrapping the call so the worker thread doesn't die. The cost is operational — the failure is logged at DEBUG, invisible in normal log streams. A future maintainer who copies this pattern without the outer try/except will get a noisy regression.

**Why it bites:** Latent / cosmetic, but the pattern propagates.
**Fix sketch:** Replace with `from .._thread_utils import safe_call_from_thread; safe_call_from_thread(app, setattr, app, "session_label", _title)`.
**Test sketch:** AST scan — no `app.call_from_thread(` inside worker bodies anywhere in `services/`.

---

### SVC5-10 [MED] `services/app_hooks.py` is a 135-line orphan duplicate of `lifecycle_hooks.py` — only kept alive by one test; drift between the two copies already exists

**Location:** `hermes_cli/tui/services/app_hooks.py` (135 lines, dead); `services/__init__.py:3-5` (alias `AppHooksService = LifecycleService`); `tests/tui/test_app_shrink_phases.py:85` (sole importer).
**Problem:** ARC2-6 (Spec 25 hygiene III) merged AppHooksService into LifecycleService. The `services/__init__.py` alias preserves the old import path. But the **file `app_hooks.py` was never deleted** — it still contains:

- `lc_reset_turn_state`, `lc_clear_output_dropped`, `lc_clear_spinner_label`, `lc_clear_active_file`, `lc_reset_response_metrics`, `lc_clear_streaming_blocks`, `lc_desktop_notify`, `lc_restore_input_placeholder`, `lc_chevron_done_pulse`, `lc_auto_title`, `lc_reset_compact_flags`, `lc_schedule_error_autoclear`, `lc_cancel_error_timer`, `lc_dismiss_info_overlays`

Each method is **a near-duplicate** of the same-named method in `lifecycle_hooks.py`. The two have already drifted: the orphan `lc_schedule_error_autoclear` uses `name="hooks.status_error_autoclear"` while the live one uses `name="lifecycle.status_error_autoclear"` — same logic, different debug tag. This was missed by the hygiene sweep because nothing imports the orphan module at runtime; only `test_app_shrink_phases.py:85` does `from hermes_cli.tui.services.app_hooks import AppHooksService`, which succeeds via the directory-as-package (the file exists) and resolves to the duplicate class.

Cost: a maintainer changing a hook body in `lifecycle_hooks.py` may believe the change is complete; the orphan is silently stale. The next ARC sweep will find this and reconcile, but the cost compounds.

**Why it bites:** Maintenance hazard; latent silent drift.
**Fix sketch:** Delete `services/app_hooks.py`. Update the one test importer to `from hermes_cli.tui.services import AppHooksService` (uses the alias from `__init__.py`). Add ILDEAD-1 gate: any module that is the target of an `__init__.py` alias must not contain class definitions duplicating the alias target.
**Test sketch:** AST sweep — `services/app_hooks.py` should not exist; the import `services.app_hooks.AppHooksService` should still resolve through alias chain.

---

### SVC5-11 [MED] `IOService.play_tte` and `IOService.stop_tte` use bare `app.call_from_thread` — same SVC3-2 / ILCFT-1 gap as SVC5-9

**Location:** `hermes_cli/tui/services/io.py:314, 345`
**Problem:**
```python
def play_tte(self, ...) -> bool:
    app = self.app
    if app._event_loop is not None and threading.current_thread() is not threading.main_thread():
        app.call_from_thread(self.play_tte_main, effect_name, text, params, done_event)  # ← bare
        return True
    ...

def stop_tte(self) -> None:
    app = self.app
    if app._event_loop is not None and threading.current_thread() is not threading.main_thread():
        app.call_from_thread(self.stop_tte_main)  # ← bare
        return
    ...
```

Both call sites are deliberately routed through the conditional thread-check, but they bypass `safe_call_from_thread` and therefore would raise `RuntimeError` on app shutdown. The caller (anim_orchestrator) doesn't wrap in try/except. The `_event_loop is not None` check doesn't catch the in-flight case: the loop exists but is no longer accepting tasks.

Spec 30's SVC3-2 marked these as candidates for migration but they were left alone because they sit under a `_event_loop is not None` guard that empirically catches most cases. The "is not None" check is removed when the loop is closed, but Textual sets `_event_loop=None` AFTER `on_unmount` completes — there is a window where the loop is closing but the attribute is still set.

**Why it bites:** Rare crash on TTE-during-shutdown. Likely contributes to occasional shutdown stack traces in the wild.
**Fix sketch:** Replace both sites with `safe_call_from_thread(app, self.play_tte_main, ...)` / `safe_call_from_thread(app, self.stop_tte_main)`. The conditional thread-check can stay outside; safe_call_from_thread already no-ops on `app=None`.
**Test sketch:** Patch `app.call_from_thread` to raise RuntimeError; call `io.play_tte(...)` from a thread; assert no exception escapes.

---

### SVC5-12 [MED] `cancel_all` blocks the event loop for ≥300ms on shutdown via `time.sleep(0.3)` — Ctrl+C teardown felt as a stall

**Location:** `hermes_cli/tui/io_boundary.py:571`
**Problem:** SVC4-5 added a SIGTERM → wait → SIGKILL escalation chain. The wait is a blunt `time.sleep(0.3)`:
```python
for pid in pids:
    try: os.kill(pid, signal.SIGTERM); killed += 1
    except ProcessLookupError: pass
time.sleep(0.3)   # ← blocks event loop for 300ms
for pid in pids:
    try: os.kill(pid, 0); survivors.append(pid)
    except ProcessLookupError: pass
```

`cancel_all` is called from `HermesApp.on_unmount` at app.py:1145 — i.e. on the event loop thread. The 300ms sleep happens AFTER the user has hit Ctrl+C; the TUI has frozen, screen is half-restored, nothing visible happens for 300ms.

If there are zero live child PIDs (the common case — agent isn't running a subprocess at exit), the sleep STILL fires. The escalation loop only does useful work when `pids` is non-empty.

**Why it bites:** Reproducible 300ms shutdown stall on every exit. Users with reflex-Ctrl+C-and-keep-typing patterns hit it constantly.
**Fix sketch:** Skip the sleep when `pids` is empty:
```python
if pids:
    time.sleep(0.3)
    ...
```
Better: poll in 50ms increments up to 300ms, returning early as soon as `os.kill(pid, 0)` raises ProcessLookupError for all pids.
**Test sketch:** Call `cancel_all(app)` with no live PIDs; assert wall time < 50ms.

---

### SVC5-13 [LOW] `TimerHandle.one_shot` `threading.current_thread() is threading.main_thread()` assertion uses bare `assert` — stripped under `-O`

**Location:** `hermes_cli/tui/_timer_handle.py:39-41, 61-63`; parallels `app.py:1300, 1307, 1320` (`_inc_active_media`, `_dec_active_media`, `_track_timer`).
**Problem:** SVC4-13 flagged the `_inc/_dec_active_media` asserts as `-O`-stripped contract checks. `TimerHandle` adds two more:
```python
assert threading.current_thread() is threading.main_thread(), (
    "TimerHandle.one_shot must be called from the event loop thread"
)
```

Same regression class. `python -O` strips the assertion; a worker thread that wrongly calls `_track_timer` will append a Timer object to `app._app_timers` and corrupt the list (Textual's set_timer is not thread-safe).

**Why it bites:** Latent if anyone deploys with `-O`.
**Fix sketch:** Replace `assert ...` with explicit `if/raise RuntimeError`. Same fix as SVC4-13. Add ILCONTRACT-1: no `assert ...` for thread-discipline checks in `_timer_handle.py` and `app.py`.
**Test sketch:** Stub `threading.current_thread` to return non-main; assert RuntimeError.

---

### SVC5-14 [LOW] `BashService.kill` SIGINT path has no `_running` reset if SIGTERM/SIGKILL escalation succeeds — race with concurrent run()

**Location:** `hermes_cli/tui/services/bash_service.py:57-91`
**Problem:** `kill()` walks SIGINT → wait → SIGTERM → wait → SIGKILL. On the happy path (SIGINT works), the function returns after `proc.wait(timeout=1.0)`. `_running` is **not** reset inside `kill()`; the worker's own `finally` at L155 resets it. That works correctly in the SIGINT case because `proc.wait` returns when the subprocess exits, the worker thread's read loop hits EOF, and the worker's finally runs.

But on the SIGKILL escalation path (`proc.wait(timeout=2.0)` after SIGTERM also times out), SIGKILL is sent and the function returns without waiting. The worker thread may still be blocked in `for line in self._proc.stdout:`. PermissionError handling at L83-87 does explicitly reset `_running` — inconsistent with the SIGKILL escalation path which does not.

Concrete window: user kills bash (Ctrl+C), kill() escalates to SIGKILL, returns. User immediately starts a new bash command. `_running` is still True (worker hasn't seen EOF yet). `BashService.run()` doesn't check `_running` — it just calls `_start_bash_worker` again. `@work(thread=True, exclusive=True, group="bash")` cancels the prior worker. Old worker's finally fires, resetting `_running=False`. New worker's `_running=True` was set in run() before dispatch. Race: order of operations is "new run() sets _running=True → old finally sets _running=False → new worker starts" — `_running=False` while new bash is running.

**Why it bites:** Subtle state corruption after SIGKILL-then-rapid-rerun. Could cause `is_running` checks elsewhere to misreport state.
**Fix sketch:** In the SIGKILL escalation path, after `os.killpg(pgid, signal.SIGKILL)`, set `self._running = False` explicitly (consistent with PermissionError path).
**Test sketch:** Patch `proc.wait` to always timeout; call `kill()`; assert `_running` is False after return.

---

### SVC5-15 [LOW] `FeedbackService.AppScheduler.after` registers timers in `_app_timers` but the wrapping `_TimerCancelToken.stop()` doesn't deregister — relies on TimerHandle.stop's `_app_timers.remove`

**Location:** `hermes_cli/tui/services/feedback.py:168-191`
**Problem:** The AppScheduler wraps `_track_timer` and returns a `_TimerCancelToken(timer)` that calls `timer.stop()`. `timer` here is a `TimerHandle` (returned from `_track_timer` → `TimerHandle.one_shot`), and `TimerHandle.stop()` does `self._app._app_timers.remove(self._timer)` — so deregister works.

BUT: `_TimerCancelToken.stop` swallows ALL exceptions:
```python
def stop(self) -> None:
    try:
        self._timer.stop()
    except Exception:  # il-ex-1-exempt: timer may already be expired/stopped
        pass
```

`TimerHandle.stop` itself has its own try/except chain. If `TimerHandle.stop` raises (which it shouldn't, given its own swallow), `_TimerCancelToken.stop` swallows again. The outer swallow is now redundant — both layers swallow the same exception class. Either is fine alone; both together obscures the actual error path. If a bug ever surfaces a real exception (not just "timer already stopped"), it's silenced twice.

**Why it bites:** Operational — cumulative double-swallow makes debug logs lie about cancellation failure modes.
**Fix sketch:** Either trust `TimerHandle.stop` (drop the try/except in `_TimerCancelToken`), or document why the second layer exists. Cleaner: remove the wrapper and just return the `TimerHandle` directly — it already implements `stop()` with the right semantics.
**Test sketch:** Patch `TimerHandle.stop` to raise a deliberate exception; cancel the token; verify the exception is logged at DEBUG, not silently dropped.

---

### SVC5-16 [LOW] `_NotifyListener._handle` doesn't release `_executor` worker slots when `_on_event` blocks on the loop — burst handling cap of 4

**Location:** `hermes_cli/tui/session_manager.py:384-417`
**Problem:** `ThreadPoolExecutor(max_workers=4, thread_name_prefix="notify-", initializer=_make_daemon)` caps concurrent handlers at 4. Each `_handle` worker reads from `conn` (blocking I/O — fine, in worker) then calls `self._on_event(...)` which under THR2-12 wraps to `safe_call_from_thread(_a, _fn, ev)`. `safe_call_from_thread` posts to the event loop and returns immediately — worker slot frees.

So normally no cap issue. BUT: if `safe_call_from_thread` is in-flight when the event loop is blocked (e.g. a long synchronous handler on the event loop side), the worker thread sits in `call_from_thread` waiting for the result. Textual's `App.call_from_thread` is blocking — it waits for the callback to complete on the loop thread.

Under a notification burst (say, 8 sessions all signal simultaneously), if the event-loop handler takes 50ms per call, 4 worker threads queue serially, total handling time = 8 × 50ms = 400ms. The remaining 4 conns sit unaccepted in the listener thread's `accept()` queue (kernel-side, fine), but the listener can't progress until a worker frees.

This is a fundamental design trade-off (don't unbounded-queue handlers), but worth documenting. The fix is to make the event-loop-side handler genuinely cheap (post a Message, return) or to use `app.call_later` for fire-and-forget semantics.

**Why it bites:** Latent — only matters under burst notification traffic. Real workloads rarely see >4 notifications/100ms.
**Fix sketch:** Document the trade-off in the class docstring. Optionally migrate `safe_call_from_thread` to a `call_later`-style fire-and-forget when the caller does not need the result.
**Test sketch:** Stub event-loop handler to sleep 50ms; burst-deliver 8 notifications; assert handlers serialize at concurrency=4.

---

## Coverage notes

- **Spec 30 (SVC4-1..16) landed cleanly:** SVC4-1 (AppScheduler.after → _track_timer ✓), SVC4-2 (TimerHandle auto-deregister ✓), SVC4-3 (notify socket assign before listen ✓), SVC4-4 (10-retry flush + counter ✓), SVC4-5 (SIGTERM→SIGKILL escalation ✓), SVC4-9 (clipboard daemon=True + teardown ✓), SVC4-10 (service teardown loop ✓ for `_svc_*` services), SVC4-11 (notify executor daemon initializer ✓), SVC4-12 (orphan session Popen kill ✓), SVC4-14 (timer name= kwargs at every site ✓ for new code).
- **Survivors clustered around naming-convention bypass:** SVC5-3 (`self.feedback` not `self._svc_feedback`), SVC5-4 (`SessionIndex.teardown` no caller), SVC5-1 (`_clipboard_svc` not `_svc_clipboard`). The hardcoded teardown loop pattern is brittle.
- **New issues in v5:** SVC5-1 (broken context-menu paste fallback), SVC5-2 (untracked theme autoclear timer racing the lifecycle path), SVC5-5 (osc52 bypasses driver), SVC5-6 (notify executor shutdown race), SVC5-10 (dead app_hooks.py duplicate), SVC5-12 (unconditional 300ms shutdown stall).
- **Carry-forward survivors from v4 not yet fixed:** SVC4-13 (assert→raise) reappears as SVC5-13 with the new TimerHandle asserts.
- **Not covered:** `services/tool_microcopy.py`, `services/keys.py`, `services/plan_sync.py`, `services/tool_tips.py`, `services/browse.py`, `services/error_taxonomy.py`, `services/session_state.py`, `services/chip_format.py`, `services/tools.py` — a focused pass over these is likely to surface 3-5 more SVC5-9/11-class call_from_thread regressions and similar.
