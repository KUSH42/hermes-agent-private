# TUI Deep Audit v3 — slice: app.py + services/ + IO/lifecycle/perf

**Date:** 2026-05-14
**Baseline:** all v2 specs (15, 17, 19) landed plus EXC-V2, TAUD-*, polish/animation.
**Method:** read-only review of the assigned slice, looking for survivors of THR2/EXC2/PRF2/IO/v2 specs, regressions introduced by the fixes, and gaps the prior audits missed.

---

## SVC3-1 [HIGH] `_log` is undefined — 4 NameError sites in app.py

**Location:** `hermes_cli/tui/app.py:991`, `993`, `1463`, `1815`
**Problem:** `app.py` binds `logger = logging.getLogger(__name__)` at line 174 and has *no* `_log` alias. Four sites use `_log.warning/.debug/.exception` and will raise `NameError` the first time the branch fires:
- L991 / L993 — v2 layout setup (`ImportError`, generic except) when `plan_panel_stub` is missing (which it is — ARC2-1 v2 finding).
- L1463 — `_mount_inline_media_widget` failure path.
- L1815 — `watch_turn_tokens_out` banner crash path — fires inside the `try/except Exception:` of a hot reactive watcher, so the only diagnostic we’d expect from the banner check turns into a silent `NameError` traceback (logged by Textual but the message is lost).

This is a regression from the v2 → polish merges; new modules under `services/` adopted `_log = logger` but `app.py` did not. Cross-cutting observation #7 in the v2 report flagged worker-shutdown discipline; this is the matching symptom on the lifecycle/error-handling side.

**Why it bites:** Banner check failures are exactly the path that fires when something else has already gone wrong (talking-while-dead). Replacing the diagnostic with a NameError loses the failure signal. v2 layout users (HERMES_DISPLAY_LAYOUT=v2) get a confusing crash log instead of the intended fall-through.
**Fix sketch:** Add `_log = logger` immediately after the `logger = …` binding at line 174 (already the canonical pattern in `services/io.py:23`). Add an AST gate `IL_LOG_ALIAS-1`: any module that uses `_log.` must define `_log` at module scope.
**Test sketch:** `ast.walk(app.py)` — for every `ast.Attribute(value=ast.Name(id="_log"))` ensure `_log` is bound at module scope (Assign target).

---

## SVC3-2 [HIGH] 30+ direct `app.call_from_thread` sites bypass `safe_call_from_thread` discipline

**Location:** `hermes_cli/tui/services/sessions.py:224, 243, 251, 264, 275, 281, 296, 314, 324, 343, 367, 397, 412, 417, 432, 433, 462, 487, 509, 515`; `hermes_cli/tui/app.py:1239, 1314, 1315`; `workspace_tracker.py` (indirect via app); `media_player.py:245, 250`.
**Problem:** Spec 15 introduced `safe_call_from_thread` in `services/_thread_utils.py` precisely so worker→loop sites stop using ad-hoc try/except RuntimeError, and `bash_service.py` adopted it. `services/sessions.py` (12 worker bodies) and the workspace workers on `app.py` still call `self.app.call_from_thread(...)` directly inside `@work(thread=True)` bodies. Each is wrapped in a giant outer `try/except Exception: _log.exception(...)` so the *worker* doesn’t crash, but on app shutdown — the exact race the helper is supposed to absorb — these raise `RuntimeError`, log a confusing exception, and abandon any subsequent cleanup steps in the worker.

The v2 cross-cutting observation #7 calls this out explicitly: "A blanket helper safe_call_from_thread would close the discipline." The helper exists; the migration is incomplete.

**Why it bites:** On Ctrl+C / app exit while a session-mgmt worker is mid-flight, you get a stack trace and the worker exits before `add_session` / `remove_session` cleanup steps run. Sessions index can be left out of sync with the actual process pool.
**Fix sketch:** Mechanical sweep: replace `self.app.call_from_thread(fn, ...)` with `from .[._]thread_utils import safe_call_from_thread; safe_call_from_thread(self.app, fn, ...)` everywhere inside `@work(thread=True)` bodies in the slice. Add `ILCFT-2`: AST gate that bans bare `self.app.call_from_thread` inside `@work(thread=True)` decorated functions in `hermes_cli/tui/**` (allow inside `_thread_utils.py` itself; allow explicit `# il-cft-exempt: <reason>`).
**Test sketch:** scan sessions.py / app.py for `(self\.)?app\.call_from_thread` inside `@work` bodies; assert zero non-exempt occurrences.

---

## SVC3-3 [HIGH] `app._app_timers` registry is write-only — most timers never register

**Location:** `hermes_cli/tui/app.py:585` (init), `app.py:1133-1138` (sweep). Grep confirms **zero** `_app_timers.append(...)` sites.
**Problem:** v2 THR2-14 created `_app_timers: list[object]` and a sweep loop in `on_unmount`, but no caller ever appends to it. Meanwhile `services/bash_service.py:51`, `services/app_hooks.py:94`, `services/lifecycle_hooks.py:262, 287`, `services/context_menu.py:364`, `services/theme.py:335`, `session_manager.py:86 (_pending_write_timer)` all call `self.app.set_timer(...)` (or `_app.set_timer`) without (a) storing the handle in `_app_timers`, (b) using `ManagedTimerMixin`, or (c) tracking it on the service for `teardown()`. The named-attribute sweep at `app.py:1123-1125` only covers eight specific names (`_anim_clock_h, _spinner_h, ...`). Every fire-and-forget `set_timer` from a service is a leak past unmount.

**Why it bites:** On rapid quit-while-active (Ctrl+C during a bash run, theme reload, or status_error autoclear), these timers fire post-unmount and either (a) hit dead widgets (silent traceback in logs), (b) reschedule themselves into a dead event loop (RuntimeError), or (c) keep the loop alive for an extra 1.5–10s. The v2 spec assumed registration but the discipline never landed.
**Fix sketch:** Either route every `set_timer` through a helper `app._track_timer(delay, cb) -> Timer` that appends to `_app_timers` AND returns the timer; or add `teardown()` to every service that owns timers and store them per-service. Then add `IL_TIMER-1` AST gate: bare `set_timer(` inside `services/` and `app.py` outside `_track_timer` / `_register_timer` is a violation.
**Test sketch:** AST scan, plus a unit test that constructs an app, fires `set_timer` from each service, calls `on_unmount`, then asserts `len(app.workers)` and `app._timers` drain to zero.

---

## SVC3-4 [HIGH] `SessionIndex` `_pending_write_timer` not cancelled — racy debounce flush

**Location:** `hermes_cli/tui/session_manager.py:74-109`
**Problem:** PRF2-2 added a 200 ms debounced flush via `app.set_timer(0.2, self._flush_index)`. Three issues:
1. **No cancel on subsequent writes.** Each `write()` checks `if self._pending_write_timer is None` and only schedules then; existing pending data is overwritten silently (`self._pending_data = data`). That part is intentional. But if many writes land in 200 ms the *last* one wins — yet the *timer* races: by the time `_flush_index` fires, the data may already have been re-replaced with newer state. Fine in steady state, but combined with `_dirty` flag flipping between `set_timer` schedule and timer fire, two writes can land where the second is dropped because `_dirty` was already cleared. Re-read of `_pending_data` is not lock-guarded against `add_session`/`remove_session` (which hold `_thread_lock` but call `self.write(...)` which mutates `_pending_data` *under* the lock, while `_flush_index` reads it on the event loop *without* the lock).
2. **`teardown()` doesn't cancel the timer.** `teardown()` synchronously writes pending data but does not `self._pending_write_timer.stop()`. The timer fires later, gets stale `_pending_data = None`, and is a harmless no-op only if luck holds — but it does grant a timer leak past app exit (combines with SVC3-3 to keep the loop ticking).
3. **App `set_timer` may not be available** when `teardown()` runs from `on_unmount`, but the *next* `write()` may try to schedule another one. No `is_mounted` / `_unmounting` guard.

**Why it bites:** Inter-process session index can desync silently. On app exit under load, you get a `[loop] timer fire after unmount` log line per stale flush.
**Fix sketch:** In `_flush_index`, hold `_thread_lock` while reading/clearing `_pending_data`. In `teardown()`, `self._pending_write_timer.stop()` first. In `write()`, refuse to schedule when `app._unmounting` is True — flush synchronously instead.
**Test sketch:** Threaded test that calls `write()` from 10 threads while a fake-app fires the timer; assert final on-disk JSON matches the last write. Second test: teardown after schedule, then assert timer is stopped (`MagicMock.stop.called == True`).

---

## SVC3-5 [MED] `Hermes app.workers.cancel_group` waits on no cancellation — observed too late

**Location:** `hermes_cli/tui/io_boundary.py:523` (`cancel_all`); workers in `safe_read_file`, `safe_write_file`, `safe_run` poll `w.is_cancelled` only at coarse checkpoints.
**Problem:** `cancel_all` is called from `app.on_unmount` (`app.py:1103-1104`) but the worker bodies only check `is_cancelled` (a) before subprocess spawn, (b) after subprocess returns, and (c) before posting the callback. `subprocess.run(timeout=N)` is the actual blocking call — it ignores cancellation. So a `safe_run` worker dispatched seconds before quit, with `timeout=30` or more, will continue running for up to its full timeout after the app dies, holding the subprocess and any leftover pipe handles. `cancel_all` returns immediately; nothing waits.

Variant in `safe_read_file` / `safe_write_file`: the worker body has **no** `is_cancelled` check at all — once the worker is in `read_text` / `write` it runs to completion regardless.

**Why it bites:** Slow xdg-open / yt-dlp / large file reads keep child processes alive across hermes exits. Cumulative leak across many sessions on a long-lived shell.
**Fix sketch:** Add a hard subprocess timeout cap in `cancel_all` (e.g. send SIGTERM to all running children of `io_boundary` group). Add `if w.is_cancelled: return` at the top of `safe_read_file` / `safe_write_file` worker bodies (cheap; no semantic change). Optionally, decorate the workers with a `_terminate_on_cancel` wrapper that pokes the child PID list.
**Test sketch:** dispatch a long sleep subprocess via `safe_run`; call `cancel_all`; assert the child PID is no longer in `os.listdir('/proc')` (linux) within 2 s.

---

## SVC3-6 [MED] `BashService._watchdog_running` is itself an untracked one-shot timer

**Location:** `hermes_cli/tui/services/bash_service.py:51`
**Problem:** EXC2-10 fix added `self.app.set_timer(1.5, self._watchdog_running)` after every `run()` call, even successful ones. The timer fires 1.5 s later and inspects `self._proc`. If the user spam-Enters bash commands faster than the watchdog interval, watchdogs stack up — each one fires and runs the harmless `_proc is None` check. No leak per se, but it interacts with SVC3-3 (untracked timer) — at app unmount any in-flight watchdog fires post-unmount with no `is_mounted` guard and hits dead state.

Also: the watchdog never re-checks whether the worker was started successfully; it only clears `_running` if `_proc is None`. If the worker did start, set `_proc`, then crashed before clearing it (e.g. the `try: subprocess.Popen` raises after `start_new_session=True` is rejected on a sandboxed Linux), the `finally` block at line 159 still clears `self._running` — so the watchdog is dead code in the success path and minimally useful in the failure path. Worth a `is_mounted` guard at least.

**Why it bites:** Compounded with SVC3-3, contributes to extra event-loop wake-ups after unmount.
**Fix sketch:** Either skip scheduling when `self._running` is already cleared after a synchronous failure (most of the cases this is meant to catch), or register through a `_track_timer` helper so unmount cancels it.
**Test sketch:** After `BashService.run("true")`, immediately `app.exit()`; assert no warning log "watchdog fired" within 2 s.

---

## SVC3-7 [MED] `analyze_complexity` memo never invalidated on file delete

**Location:** `workspace_tracker.py:444-507`
**Problem:** PRF-7 mtime memo keys on `(path, st_mtime_ns)`. If a file is deleted then a new file with the same path is created, the new mtime_ns will be different — fine. But if a file is moved-then-restored with `touch -r`, the mtime can be identical and stale results are returned. More importantly, the memo grows to 2048 entries and uses FIFO eviction via `next(iter(...))` — Python guarantees insertion order, so the *oldest* entry is evicted. But entries are keyed by `(path, mtime_ns)` so the same path can have unbounded distinct entries over a long session (one per edit). On a heavily-edited repo over a multi-hour session, 2048 entries fill quickly with multiple staleness layers per path.

Less importantly: the memo is module-global and never cleared on `/reload` or workspace switch (`session_switch`). Cross-session contamination between worktrees.

**Why it bites:** Memory growth (mild); cross-session bleed on long-running parents that swap worktrees.
**Fix sketch:** Cap entries-per-path to last-N (say 2) so old `(path, mtime)` tuples evict when a new mtime is recorded for the same path. Hook `lc_session_switch_cleanup` to clear the memo.
**Test sketch:** Synthesise 5000 mtime variants for one path; assert memo size stays bounded.

---

## SVC3-8 [MED] `os.write(sys.stdout.fileno(), ...)` in OSC modules races Textual's writer

**Location:** `osc52.py:89`, `osc_progress.py:46, 56`, `app.py:1157` (`_get_renderer().delete_all_sequence()`).
**Problem:** All four sites are documented "must only be called from the Textual event loop thread" but actually do a raw `os.write` to fd 1 — bypassing whatever buffer/lock Textual's `Driver` uses for terminal output. Textual writes to stdout via a single writer task; an interleaved `os.write` from the same thread is *usually* safe (single-thread, byte-stream), but during animations or with TTE active, the OSC sequence can land *inside* a CSI sequence boundary. Symptom is rare (single garbled frame) and dismissable.

Additionally, `osc_progress.py` does no tmux DCS passthrough (`osc52.py` does, at L86). Inside tmux without `set-clipboard on` style passthrough, the progress sequence falls on the floor *and* the tmux status line glitches.

**Why it bites:** Rare visual glitches; tmux users get no progress bar even on supported outer terminals.
**Fix sketch:** Route all OSC writes through `app.driver.write(...)` or similar (Textual provides `App._driver._file.write`). Add tmux DCS passthrough to `osc_progress` matching the pattern in `osc52.write`.
**Test sketch:** Mock `os.write`; assert no calls during writes — they go through the driver. Manual: under tmux, verify progress bar.

---

## SVC3-9 [MED] `OSC8` injection has no tmux passthrough — links leak as raw bytes in inner pane

**Location:** `osc8.py:32-33, 78-113`. `_osc8_supported()` returns True for VTE / Kitty / iTerm / WezTerm, but never checks `$TMUX`.
**Problem:** Unlike `osc52.write` which wraps in `\033Ptmux;...\033\\` when TMUX is detected, `inject_osc8` emits bare `\033]8;;url\033\\` sequences. Inside tmux on a Kitty outer terminal, tmux strips the OSC and the *inner* pane sees nothing — links are dead. On a tmux-passthrough-disabled outer terminal, the inner pane sees garbled chars. Either way, the user-facing promise is broken silently.

**Why it bites:** Half of remote-development users (tmux + Kitty/WezTerm/iTerm) lose link clickability with no diagnostic.
**Fix sketch:** Detect tmux, wrap in DCS passthrough — or fall back to disabled if tmux's `allow-passthrough` is not on (no good runtime probe; treat as disabled-in-tmux by default with `HERMES_OSC8=1` override).
**Test sketch:** With `TMUX=set HERMES_OSC8=1`, assert injected output begins with `\x1bPtmux;` (or returns text unchanged if we choose the disabled path).

---

## SVC3-10 [MED] `_NotifyListener` writes lock-free `_sock = srv` then re-reads under lock

**Location:** `session_manager.py:319-339`
**Problem:** `_run` does `srv = socket.socket(...)`, `srv.bind`, `srv.listen`, **then** `with self._lock: self._sock = srv`. `stop()` from the event-loop side does `with self._lock: if self._sock: self._sock.close()`. Race: if `stop()` fires before the listener thread reaches the `with self._lock` block, the bind/listen run to completion but stop's `close()` runs on the *old* `None`. The thread then loops on `srv.accept()` (1 s timeout) and only sees `_stop_event.is_set()` after the next timeout cycle — up to 1 s of delay during teardown.

Lower-impact but related: when `bind` raises, the outer `except OSError` (L335) logs but the thread *cannot publish* the failure to the event loop. `init_sessions` already returned, so the user gets no visible signal that notifications are dead. Spec 19 fix added the `_log.warning` but didn't surface to the UI.

**Why it bites:** Up-to-1-s teardown stall in worst case; silent disable of cross-session notifications.
**Fix sketch:** Move the `_sock = srv` assignment under the lock *before* `srv.listen` (or assign after listen but before the `while`). Surface bind failure: `safe_call_from_thread(self._app, lambda: self._app._flash_hint("notifications disabled", 2.0))` if `app` was provided.
**Test sketch:** Race test: spawn 100 listener+stop pairs, assert all complete within 100 ms total.

---

## SVC3-11 [MED] `_init_workspace_tracker` worker error handler swallows tracker assignment

**Location:** `app.py:1221-1241`
**Problem:** TAUD-1 hardened this worker with an outer `try/except`. Good. But the inner `subprocess.check_output` already has its own swallow at L1234 — so the outer block only catches construction failures of `WorkspaceTracker(...)` and `GitPoller(...)`. If those raise (e.g. NULs in repo path, OSError opening git config), the exception is logged but `self._workspace_tracker` stays `None` forever — the UI never gets a working tracker, but `_workspace_polling_desired()` keeps returning False so the user never knows.

No retry, no degraded-mode fallback, no surfaced error. The intent of the helper is to be silent; the side-effect is permanent disablement.

**Why it bites:** Edge-case repos break workspace overlay with zero diagnostic.
**Fix sketch:** On outer-except, construct a *non-git* tracker (`WorkspaceTracker(root, is_git_repo=False)`) so the UI is at least populated, and `_log.warning` with surface via `app._flash_hint("workspace tracker disabled", 3.0)`.
**Test sketch:** Patch `WorkspaceTracker.__init__` to raise; run `_init_workspace_tracker`; assert `app._workspace_tracker` is non-None and `is_git_repo == False`.

---

## SVC3-12 [MED] `IOService.flush_output` retry uses `asyncio.sleep(0)` — same loop tick, no progress

**Location:** `services/io.py:185-209`
**Problem:** When the output queue is full, `_send_flush()` does `await asyncio.sleep(0)` then retries `put_nowait(None)`. `sleep(0)` yields once but doesn’t let the consumer drain anything substantial — the consumer is the same `_consume_output` coroutine; if it's the one blocking, a single tick rarely frees enough capacity. The retry almost always fails again, and the log message says "sentinel dropped after retry; turn flush will be skipped". The effective code path is: try once, yield, try once more, give up.

Better: a small bounded retry loop (3 attempts with `asyncio.sleep(0)`) or actually wait for the consumer to drain a fixed number of items via a `loop.call_soon` chain.

**Why it bites:** End-of-turn flush silently lost under load; ThinkingWidget never deactivates, spinner appears frozen.
**Fix sketch:** Retry up to N=3 with `await asyncio.sleep(0)`; on final failure, drop one queued chunk from the head (oldest) to make room for the sentinel — sentinel is more important than the oldest queued text for turn-end correctness.
**Test sketch:** Pre-fill queue to capacity; call `flush_output`; assert the sentinel landed (queue contains None) by simulating a consumer drain.

---

## SVC3-13 [LOW] `EnvironmentLatencyProbe.tick` log levels invert for healthy soft-over

**Location:** `perf.py:367-381`
**Problem:** When `jitter > count_threshold_ms` we `log.warning` AND `self._alarm.observe(...)`. When `budget_ms < jitter <= count_threshold_ms`, we just `log()` (info) "soft-over" — but with `count_threshold_ms = max(budget_ms, 50.0)`, the "soft-over" band only exists when `budget_ms < 50`. The default `budget_ms=50` makes the soft-over branch dead in production. Trivial dead code, but the log shows "interval=Xms jitter=Yms soft-over" lines that look meaningful to humans grepping logs — and never fire in default config.

**Why it bites:** Confusing diagnostic surface; tests that exercise small-budget probes hit a branch production never sees.
**Fix sketch:** Drop the soft-over branch when `budget_ms >= 50`; or unify the threshold semantics. Either way, document `count_threshold_ms` overrides for the dead branch.
**Test sketch:** AST: assert no branch unreachable under default budget.

---

## SVC3-14 [LOW] `_analyze_complexity_memo` FIFO eviction picks **insertion order** not LRU

**Location:** `workspace_tracker.py:500-505`
**Problem:** `next(iter(_analyze_complexity_memo))` evicts the oldest *inserted* entry, regardless of access recency. Hot paths get evicted alongside cold paths. Use `collections.OrderedDict` + `move_to_end` on read, or just `functools.lru_cache(maxsize=2048)` on a key-only function and let Python handle it.

**Why it bites:** Slightly worse cache hit rate; not load-bearing.
**Fix sketch:** Convert to `lru_cache(maxsize=2048)` keyed on `(path, st_mtime_ns)`.
**Test sketch:** None needed beyond a hit-rate assertion if anyone cares.

---

## SVC3-15 [LOW] `desktop_notify._last_fired` dict trim runs on **every** notify, not on insert overflow

**Location:** `desktop_notify.py:65-73`
**Problem:** Spec 19 EXC2-8 added eviction. The implementation iterates the entire dict on every call to find expired entries (O(N) per notify, even when N stays well below `_MAX_TRACKED`). For a chatty session with hundreds of dedupe candidates, this scales but is wasted work since the dedup window is 10 s and bursts saturate at the burst rate.

Trivial perf nit; the existing fix is correct. Could move the sweep behind `if len(_last_fired) > 32` so it amortizes.

**Why it bites:** Negligible.
**Fix sketch:** Guard sweep on `len(_last_fired) >= 32`; gate hard-cap on `> _MAX_TRACKED`.
**Test sketch:** None.

---

## SVC3-16 [LOW] `headless_session.OutputJSONLWriter` writes on the same thread as the agent — blocking I/O on agent loop

**Location:** `headless_session.py:32, 46-51`
**Problem:** Headless path opens `self._fp = open(path, "a")` and writes synchronously on every chunk. No `io_boundary` indirection because there's no Textual app — but the rotation `_rotate()` opens twice and rewrites up to 2000 lines under lock. On a slow disk this stalls the agent. Slow-rotation pause is what callers will report as "agent froze for a second every 2000 lines".

Trivial; headless is fine-trade off, but worth noting as an explicit defect since `headless_session.py:1` is in our slice.

**Why it bites:** Agent throughput hiccup on rotation in headless mode.
**Fix sketch:** Buffered write + flush every N lines; or move rotation to a background thread protected by a lock.
**Test sketch:** Microbenchmark: 5000 writes, measure max single-write latency at 2000-line boundary.

---

## SVC3-17 [LOW] `_active_media_count` mutated without lock from event loop and from worker callbacks

**Location:** `app.py:558` + `media_player.MpvPoller.stop` / callbacks. All current touch points run on the event loop (callbacks are marshalled via `app.call_from_thread`), so it's de facto safe.
**Problem:** Comment claims "event-loop only" but `MpvController.stop` is called from `app.on_unmount` *and* from button callbacks. As long as Textual continues to serialise these on the loop, no race. The risk is future code adding a "stop from worker" path: there's no contract enforcement. The current `app._active_media_count` is bare `int`, not a reactive — so a stray `+=1` from a worker would silently corrupt.

**Why it bites:** Latent — no current bug, but the comment makes the contract invisible to maintainers.
**Fix sketch:** Either convert to `reactive[int]` (makes mutation traceable) or add `assert threading.current_thread() is threading.main_thread()` on mutation sites.
**Test sketch:** None.

---

## SVC3-18 [LOW] `services/sessions.py` `init_sessions` doesn't error when `validate_socket_path` would reject

**Location:** `services/sessions.py:78-89`. `validate_socket_path` is called only inside `create_new_session` (L249), not during `init_sessions` for the **current** session.
**Problem:** On macOS the unix-socket path cap is 104 chars. If the user passes a long `--worktree-session-id` (or has a deep `session_dir`), the listener bind silently fails at `socket.bind` inside `_NotifyListener._run`, which logs but the UI shows nothing. `init_sessions` could pre-validate and surface a clear error before even constructing the listener.

**Why it bites:** Silent feature disable on cramped paths.
**Fix sketch:** Call `_session_mgr.validate_socket_path(own_session_id)` before constructing the listener; on ValueError, flash hint and skip listener creation entirely.
**Test sketch:** Patch session_dir to a 200-char string; assert init logs and the listener is None.

---

## Coverage note

Read every file in the slice; v2 specs landed but discipline drift is the main theme — both `_log` aliasing (SVC3-1) and `safe_call_from_thread` migration (SVC3-2) stopped halfway. The `_app_timers` registry (SVC3-3) was wired with no producers, which is the worst kind of refactor: a sweep that runs over empty data. SVC3-4/5/6/10 are real lifecycle hazards under stress. The rest are accumulated nits and one tmux gap (SVC3-9) that affects a real user demographic.

Not covered in this pass (other agents own these): `services/theme.py`, `services/tool_microcopy.py`, body_renderers, response_flow, widgets/, overlays/, tool_blocks/. The slice as scoped focuses on app/services/IO/lifecycle/perf. I did not exhaustively read `services/feedback.py`, `services/commands.py`, `services/watchers.py`, `services/tools.py`, `services/keys.py`, `services/spinner.py`, or `services/lifecycle_hooks.py` — sampled grep only. A separate pass on the larger services would likely surface more SVC3-2-style bare `call_from_thread` and SVC3-3-style untracked timers.
