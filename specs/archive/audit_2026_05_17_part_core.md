# Core App + Lifecycle audit — 2026-05-17

Scope: `hermes_cli/tui/app.py`, `session_manager.py`, `state.py`, `app_constants.py`, `app_utils.py`, all in-scope `services/*.py`, `messages.py`, `pane_manager.py`, `headless_session.py`, `io_boundary.py`, `perf.py`.

Severity legend: HIGH = correctness, data-loss, or thread-safety bug; MED = silent failure, leak, or maintenance hazard; LOW = polish / dead code / hygiene.

---

## A. Exception handling — CLAUDE.md Rule 12 violations

### [HIGH] CORE-1 `on_unmount` swallows a `_pending_exec` failure that orphans a session switch
**File:** `hermes_cli/tui/app.py:1233-1239`
**Problem:** `_pending_exec` is the deferred `os.execvp(...)` that switches to another worktree session. If it raises, the swallowed `except Exception: pass` (no log) leaves the user back at a dead app with no diagnostic — and no replacement process. The comment-less swallow violates the project rule and the "fail-loud" CLAUDE.md Rule 12.
**Fix:** `_log.exception("pending session-switch exec failed: %s", _exec)` inside the except; if `execvp` failed, also surface a stderr write so the parent terminal is not left blank.

### [HIGH] CORE-2 `on_unmount` pane-layout save swallows silently — lost layout on crash exit
**File:** `hermes_cli/tui/app.py:1221-1231`
**Problem:** `_session_mgr.save_layout_blob(...)` may raise (disk full, permission). Swallowed with bare `pass`. Users see their pane layout reset on next run with no diagnostic in logs.
**Fix:** `_log.warning("pane layout save failed at unmount", exc_info=True)`.

### [HIGH] CORE-3 `echo_user_message` swallows non-NoMatches failures
**File:** `hermes_cli/tui/app.py:1480-1503`
**Problem:** Only `NoMatches` is excepted. Inner `UserMessagePanel(...)`, `panel.mount(...)`, `call_after_refresh` can raise other exceptions (TypeError on bad image count, AttributeError on torn-down panel). Those propagate to the agent thread via `call_from_thread`, which silently swallows them as well. Net effect: the user submits text, nothing visible appears, no log.
**Fix:** Add an outer `except Exception: logger.exception("echo_user_message failed for text len=%d", len(text))` so the failure is captured even when NoMatches did not apply.

### [HIGH] CORE-4 `_HermesScreen._forward_event` swallows `get_widget_at` errors with no log
**File:** `hermes_cli/tui/app.py:225-228`
**Problem:** A bare `except Exception: return` (exemption tag "non-critical; failure is safe to ignore") suppresses real bugs in `get_widget_at` and silently breaks right-click forwarding. Right-click bugs are user-visible and reproducible; they belong in the log.
**Fix:** `_log.debug("_HermesScreen._forward_event: get_widget_at failed", exc_info=True)` before `return`.

### [HIGH] CORE-5 `lc_chevron_done_pulse` swallows registration of a tracked timer
**File:** `hermes_cli/tui/services/lifecycle_hooks.py:255-264`
**Problem:** `_track_timer(0.4, lambda: app._svc_spinner.set_chevron_phase(""), ...)` may raise (e.g., `RuntimeError` if `_unmounting`). The except logs at debug. The wider problem is that the returned timer handle is discarded — even when registration succeeds, the timer is registered in `_app_timers` but the local reference is dropped, so callers cannot cancel it early (e.g. on a new turn starting inside 0.4s, two timers stack and one fires after the second turn started, re-clearing the freshly-set phase).
**Fix:** Track the chevron-clear timer separately on `LifecycleService` and cancel a prior outstanding one before scheduling a new one.

### [MED] CORE-6 `SessionIndex.read` returns empty dict on corruption with no log
**File:** `hermes_cli/tui/session_manager.py:68-75`
**Problem:** `json.JSONDecodeError` or `OSError` → `return {"active_session_id": "", "sessions": []}`. Comment says "swallow" with no `_log.warning`. On real corruption (truncated sessions.json from a crash) the user sees their session list silently disappear with no breadcrumb. Subsequent `write()` will then overwrite the truncated file with the empty layout, destroying recoverable data.
**Fix:** `logger.warning("sessions.json read failed (%s); returning empty index", exc, exc_info=True)`. Consider also renaming the corrupt file to `sessions.json.corrupt.<ts>` before overwriting.

### [MED] CORE-7 `_apply_min_size_overlay` swallows `screen.query` ScreenStackError silently
**File:** `hermes_cli/tui/app.py:1155-1158`
**Problem:** `ScreenStackError` swallowed with `pass`. When this fires mid-shutdown it is benign, but during normal operation it indicates the screen stack is in an unexpected state — exactly the kind of bug that should be logged.
**Fix:** `_log.debug("_apply_min_size_overlay: screen stack unavailable", exc_info=True)` to keep teardown quiet but leave breadcrumbs.

### [MED] CORE-8 `_NotifyListener._handle` swallows OSError without log
**File:** `hermes_cli/tui/session_manager.py:414-415`
**Problem:** Outer `except OSError: pass` masks real read failures (broken socket, partial JSON). The "il-ex-1-exempt: swallow" tag has no reason after the colon — violates the IL-8 reason-vocabulary rule (see `feedback_il8_reason_vocabulary.md`).
**Fix:** `logger.debug("_NotifyListener._handle: conn read failed", exc_info=True)` and tag with a known reason keyword ("detached"/"unavailable").

### [MED] CORE-9 `send_notification` returns False with no log on OSError
**File:** `hermes_cli/tui/session_manager.py:432-433`
**Problem:** Cross-session notifications failing silently is exactly the kind of debugging nightmare CLAUDE.md Rule 12 forbids. A boolean return is not a substitute for a log entry; callers rarely check the return.
**Fix:** `logger.debug("send_notification failed: %s -> %s", socket_path, event.get('type'), exc_info=True)`.

### [MED] CORE-10 `_session_db` access path: `try_auto_title` writes status_error without exc_info to user
**File:** `hermes_cli/tui/services/commands.py:807-819`
**Problem:** The inner `_save_title_fn` logs at debug only. If the title save fails, the user has no indication. `run_worker(... thread=True)` then has its own except at debug — two layers of "quiet" combine to make the silent-failure mode dominant. The outer except (`_log.debug("try_auto_title: run_worker failed", exc_info=True)`) on `run_worker` is wrong — `run_worker` returns a Worker; it does not raise here under normal operation. The try/except adds noise without value.
**Fix:** Drop the outer try; promote `_save_title_fn` failure to `_log.warning`, since this is a real user-visible feature.

### [MED] CORE-11 `SessionManager.save_layout_blob` swallows OSError silently
**File:** `hermes_cli/tui/session_manager.py:242-249`
**Problem:** Layout-blob persistence is a user-feature; silent OSError loss means the user keeps seeing their layout reset and never sees a diagnostic. The bare `pass` with `il-ex-1-exempt: swallow` is below the project bar.
**Fix:** `logger.warning("save_layout_blob failed for %s", session_id, exc_info=True)`.

### [MED] CORE-12 IL reason vocab violations: many "swallow" tags
**File:** Across `session_manager.py` (lines 74, 143, 176, 226, 233, 235, 248, 258, 267, 331, 342, 376, 385, 402, 415, 419, 432) and `services/io.py` (105, 110, 146, 182, 193, 235, 281, 303, 343)
**Problem:** Per `feedback_il8_reason_vocabulary.md`, `il-ex-1-exempt:` must use a known keyword from `_IL8_JUSTIFICATION_RE`. The literal "swallow" with no further keyword is not in the approved set; future gate widening will flag every one.
**Fix:** Replace bare "swallow" with one of "detached", "unavailable", "safe to skip", or add the explanatory clause expected by the gate.

---

## B. Thread safety / call_from_thread / event loop

### [HIGH] CORE-13 `dispatch_input_submitted` puts on `cli._pending_input` from event-loop without any thread marshalling guarantee
**File:** `hermes_cli/tui/services/keys.py:677, 688, 707-708`
**Problem:** `_pending_input` is the cross-thread queue read by the agent thread. The lines `self.app.cli._pending_input.put(payload)` run on the event loop — which is fine — but there is no explicit invariant comment, and `put()` on a `queue.Queue` blocks if the queue is bounded and full. A blocking call on the event loop is a frame-stutter trap.
**Fix:** Confirm `_pending_input` is unbounded or switch to `put_nowait(...)` with a try/except `Full` that flashes the user.

### [HIGH] CORE-14 `lc_session_switch_cleanup` uses `put_nowait` but `response_queue` may be unbounded with no put-side limit
**File:** `hermes_cli/tui/services/sessions.py:572-598`
**Problem:** Before `execvp` replaces the process, the cleanup hook fans out sentinels into every pending overlay's `response_queue`. Two issues:
  (a) The `put_nowait(sentinel)` happens before the cleanup verifies the agent thread is actually waiting — if it has already exited, the sentinel sits forever and leaks.
  (b) `app.cli.agent.interrupt()` is called without first checking that interrupt is idempotent. If a prior interrupt is mid-flight, double interrupt has historically caused unpredictable cli state.
**Fix:** Document the contract on `interrupt()` (idempotent or not), and check `getattr(state, '_consumed', False)` flag before put.

### [HIGH] CORE-15 `_dec_active_media` clamp masks bugs
**File:** `hermes_cli/tui/app.py:1289-1294`
**Problem:** `self._active_media_count = max(0, self._active_media_count - 1)` silently clamps to 0 on underflow. Underflow means an `inc` was missed somewhere — a real bug. The assertion only guards thread-affinity, not balance.
**Fix:** Add a debug-level warning when `_active_media_count == 0` and dec is called: `if self._active_media_count == 0: _log.warning("dec_active_media underflow")`.

### [MED] CORE-16 `_track_timer` asserts main-thread, but callers in workers wrap in `safe_call_from_thread` — the assert is redundant with `call_from_thread`'s own guarantee, but the contract is undocumented
**File:** `hermes_cli/tui/app.py:1332-1341`
**Problem:** A worker thread that forgot the `safe_call_from_thread` wrap and called `_track_timer` directly would raise `RuntimeError` (good). But the docstring only says "MUST be called from the event-loop thread" without explaining the safe-cft pattern; new contributors will likely add a try/except and silently swallow.
**Fix:** Strengthen the docstring with the canonical worker→loop pattern: "from a worker, wrap with `safe_call_from_thread(app, app._track_timer, ...)`; do NOT call directly."

### [MED] CORE-17 `_consume_output`: `_perf_chunk_seq` mutation is not protected, but appears event-loop-only (correct) — but stale-read risk if other code mutates from elsewhere
**File:** `hermes_cli/tui/services/io.py:112-114`
**Problem:** `app._perf_chunk_seq` is read-modify-write on the event loop only. No issue today, but the attribute is not declared on `HermesApp.__init__`; it materialises lazily via `getattr(... 0)`. A typo elsewhere (e.g., a test that writes `_perf_chunk_seq` while consuming concurrently) would never error.
**Fix:** Declare `self._perf_chunk_seq: int = 0` in `HermesApp.__init__` so it is auditable and grep-able.

### [MED] CORE-18 `SessionIndex.write` schedules a timer on the event loop from a worker thread without thread guard
**File:** `hermes_cli/tui/session_manager.py:99-101`
**Problem:** `app._track_timer` requires the main thread (CORE-16). `SessionIndex.write` may be called from any thread (every `@work(thread=True)` in `sessions.py` writes via `index.add_session`/`remove_session`). The `_track_timer` call inside `write()` would raise `RuntimeError`. The "headless or shutting down" branch above is the only safe path from workers.
**Fix:** In `write()`, detect non-main-thread and route the timer schedule through `safe_call_from_thread(app, app._track_timer, ...)` — or fall through to the synchronous write path always when off-loop. This is a latent crash waiting on a real worker hitting the timer branch.

### [MED] CORE-19 `_NotifyListener._run` race: socket may be reassigned after `_handle` submission to executor
**File:** `hermes_cli/tui/session_manager.py:370-379`
**Problem:** `stop()` closes `self._sock` and joins `_run`. Daemon `_handle` workers run on the executor and are not joined (`shutdown(wait=False)`); they may still hold a `conn` from a prior accept and try to `recv` after the listener exits. This is benign on shutdown but a clean shutdown ordering bug.
**Fix:** Document that in-flight `_handle` callbacks may race with shutdown and rely on `safe_call_from_thread` to drop late events.

### [LOW] CORE-20 `_inc_active_media` / `_dec_active_media` are paired but `assert` not `raise` — silently noop in optimised Python
**File:** `hermes_cli/tui/app.py:1284-1287`
**Problem:** `assert threading.current_thread() is threading.main_thread()` is stripped by `python -O`. The thread-safety guarantee disappears under optimisation flags. CLAUDE.md Rule 12 ("fail loud") favours `if not ...: raise RuntimeError(...)` in production.
**Fix:** Replace asserts with `if ... is not threading.main_thread(): raise RuntimeError(...)`.

---

## C. Lifecycle / mount-order / teardown

### [HIGH] CORE-21 `compose()` mounts `ContextMenu` and `FPSCounter` but `on_mount` queries `#input-area` before `is_mounted` checks
**File:** `hermes_cli/tui/app.py:986-994`
**Problem:** `self.query_one("#input-area").focus()` runs in `on_mount` and is excepted only on NoMatches. If `#input-area` exists but its parent is not yet fully mounted (`Horizontal#input-row` is built but its children not attached), the call may succeed but `focus()` quietly fails later. This is the kind of mount-order assumption flagged in `reference_textual_impl_gotchas.md`.
**Fix:** Wrap in `self.call_after_refresh(lambda: self.query_one("#input-area").focus())` to ensure first-paint has completed before focus.

### [HIGH] CORE-22 `compose()` yields `InterruptOverlay` inside a `Vertical#overlay-layer` that is composed BEFORE all panels — but layer attribute applies only after CSS resolves
**File:** `hermes_cli/tui/app.py:845-847`
**Problem:** `LAYERS = ("default", "overlay")` is declared, but the actual `Vertical#overlay-layer` doesn't carry the `layer:` style; it relies on its children having `layer: overlay` in their CSS. If a child overlay forgets `layer: overlay`, it will paint underneath the panel, producing the classic "hidden interrupt" bug. There is no compile-time check.
**Fix:** Either set `layer: overlay` on `#overlay-layer` itself, or document the contract loudly in the Vertical's docstring/CSS comment.

### [MED] CORE-23 `shutdown_services` iterates `_service_registry` but does NOT shut down `feedback` (registered via `register_service("feedback", ...)`) before `_svc_*` services that may flash hints during teardown
**File:** `hermes_cli/tui/app.py:1306-1319` + 614-625
**Problem:** Iteration order in `list(self._service_registry.items())` is dict-insertion order, so `"feedback"` is shut down first (before other services). Other services' `teardown()` paths sometimes call `self.app.feedback.flash(...)` (e.g. `flash_sessions_max`, status-error timer cleanup). Calling flash on a torn-down feedback service hits `self._channels` after `shutdown()` cleared it. The default `teardown()` is a no-op so most don't, but the order is fragile.
**Fix:** Shut down `feedback` LAST. Either insert a manual teardown-order list, or rename `feedback` to `_z_feedback` so dict order puts it last.

### [MED] CORE-24 `on_unmount`: `_unmounting = True` is set BEFORE `cancel_all` but timer callbacks may still be queued; race with the timer loop
**File:** `hermes_cli/tui/app.py:1170-1196`
**Problem:** Setting `_unmounting = True` then iterating `_app_timers` and stopping them is correct for new timers, but a timer that was just about to fire (Textual schedules tick callbacks on the loop) can still execute its body in this same loop iteration, observing `_unmounting=True` only if it checks. Many tracked-timer callbacks (e.g. `lambda v=error: app._svc_watchers.auto_clear_status_error(v)`) do not check.
**Fix:** Every tracked-timer callback should defensively check `if app._unmounting: return`. Or: add an internal flag in `_track_timer` that wraps the callback with this check.

### [MED] CORE-25 `register_service` overwrites previous instance silently
**File:** `hermes_cli/tui/app.py:1298-1304`
**Problem:** If a service is registered twice (typo or test setup error), the old instance is dropped with no warning. The old instance's `teardown()` is never called, leaking timers/threads.
**Fix:** Raise on duplicate or at minimum `_log.warning("re-registering service %r over existing instance", name)`.

### [MED] CORE-26 `LifecycleService.teardown` clears the registry but `app.hooks` and `app._svc_app_hooks` still point at the dead `LifecycleService`
**File:** `hermes_cli/tui/services/lifecycle_hooks.py:323-325` and `app.py:651-652`
**Problem:** After `teardown()`, `app.hooks.fire(...)` is a silent no-op because `_shutdown=True`. But the alias attributes are not cleared. New code that fires events post-teardown gets silent drops — exactly the silent-failure mode the project forbids.
**Fix:** Null out `app.hooks` and `app._svc_app_hooks` in `teardown` so post-teardown fires raise AttributeError loudly. Or have `fire()` log a warning when called after `_shutdown`.

### [MED] CORE-27 `on_mount` calls `self._anim_clock_h = self.set_interval(1/15, ...)` without try/except; `set_interval` can fail during fast mount→unmount cycles in tests
**File:** `hermes_cli/tui/app.py:972`
**Problem:** Tests that mount and immediately unmount the app via pilot pause can race `set_interval`, raising `MessagePumpClosed`. There is no protective guard. The chain `_anim_clock_h`, `_spinner_h`, `_fps_h`, `_duration_h`, `_metrics_h` all share the same exposure.
**Fix:** Wrap the timer-bringup block in try/except `MessagePumpClosed` and log at debug — and skip the rest of `on_mount` if the app is already shutting down.

### [LOW] CORE-28 `_HermesScreen._forward_event` mutates `event._set_forwarded()` twice on the `widget is self` branch
**File:** `hermes_cli/tui/app.py:222, 233-234`
**Problem:** `event._set_forwarded()` runs at line 224 unconditionally, then again at line 233 inside the `widget is self` branch. Duplicate calls are idempotent in current Textual but indicate the code was copied without simplification.
**Fix:** Delete the second `event._set_forwarded()` on line 233.

---

## D. Mixin/MRO and reactive misuse

### [MED] CORE-29 `watch_*` methods unconditionally call `self._svc_watchers.*` even when `_unmounting` was set after the message was queued
**File:** `hermes_cli/tui/app.py:2412-2486`
**Problem:** All `watch_*` methods guard `if self._unmounting: return`. Good. But `WatchersService.on_status_compaction_progress` and similar handlers internally fire `app.hooks.fire(...)` which post-shutdown is a silent no-op. Combined: a compaction event arriving during teardown silently drops the cleanup hook chain. Better to gate at message dispatch.
**Fix:** Combine the `_unmounting` guard with explicit logging at debug when a watcher returns early — so post-mortem investigation can attribute the dropped event.

### [MED] CORE-30 Reactive `highlighted_candidate: reactive = reactive(None)` has no type parameter; mistypes go undetected
**File:** `hermes_cli/tui/app.py:421-422`
**Problem:** The reactive is intentionally untyped to avoid an import cycle, but that defeats Textual's typed-reactive validation. A wrong type assigned to `highlighted_candidate` will only fail at the watcher's `isinstance(c, _PC)` check (line 597 in watchers.py) — and then silently drop.
**Fix:** Break the import cycle (move the candidate types to a leaf module) and type the reactive properly. If that's too invasive, at least narrow the reactive to `reactive[object | None]` so static-analysis catches None-vs-truthy mistakes.

### [LOW] CORE-31 `watch_status_phase` reads `old`/`new` positional args while sibling watchers use `value` only — inconsistent signature
**File:** `hermes_cli/tui/app.py:2476-2481`
**Problem:** `watch_status_phase(self, old: str, new: str)` is the only `watch_*` in this file taking (old, new). Sibling watchers (e.g. `watch_yolo_mode`) also need the previous value, and Textual provides it — but the rest of the file relies on a one-arg form. The inconsistency is benign now but trips new contributors.
**Fix:** Add a brief comment that Textual supports both 1- and 2-arg watcher signatures; document the project default.

---

## E. Memory / timer / worker leaks

### [HIGH] CORE-32 `_revert_timers` in `CommandsService` is appended-only — leaks timer handles for the lifetime of the app
**File:** `hermes_cli/tui/services/commands.py:51-60, 544, 774`
**Problem:** `_revert_timers.append(...)` adds a tracked timer per `/anim` engine preview. `teardown()` cancels them at shutdown, but in a long-running session a user who repeatedly tries `/anim X` accumulates the entries (the timer object remains in the list even after firing). The list grows without bound; each stopped Timer still occupies memory and a slot.
**Fix:** In the timer callback, remove `self` from `_revert_timers` after firing — or use a `weakref.WeakSet`.

### [MED] CORE-33 `tte` overlays leave no audit trail on `play_effects_async` partial failures during suspend
**File:** `hermes_cli/tui/services/io.py:240-262`
**Problem:** `self.app._suspend_busy = True` is set inside `try:`, the suspend ctxmgr runs, and the finally resets. If `suspend()` itself raises (rare), `_suspend_busy` is still reset — but if `_suspend_busy` was already True at entry (race), we early-return False and never re-set. Acceptable, but the early-return path returns False without flashing a user hint. The user clicks `/tte X`, nothing happens, and they have no clue why.
**Fix:** Surface the busy state via `app._flash_hint("TTE busy", 1.5)` on early return.

### [MED] CORE-34 `_NotifyListener._executor` is fire-and-forget; in-flight handlers can outlive shutdown(wait=False)
**File:** `hermes_cli/tui/session_manager.py:348`
**Problem:** `_executor.shutdown(wait=False)` does not cancel in-flight `_handle` calls. They will try to call `_on_event` (which wraps `safe_call_from_thread`) after the app is gone. The `safe_call_from_thread` catches `RuntimeError`, but in the gap before the loop closes there is a brief window where the call lands on a torn-down app.
**Fix:** Already partially mitigated by safe_call_from_thread; document the contract here.

### [MED] CORE-35 `IOService.write_output` enqueues to `_output_queue` but does not check `_unmounting`; chunks queued after teardown are leaked
**File:** `hermes_cli/tui/services/io.py:158-194`
**Problem:** Once `on_unmount` runs, the consumer worker is cancelled but `write_output` keeps accepting puts (event_loop is still alive briefly). Those puts are buffered in the queue and never drained.
**Fix:** Add `if getattr(app, "_unmounting", False): return` at top of `write_output`.

---

## F. Hygiene / dead code / consistency

### [LOW] CORE-36 `app.py` imports `enum`, `dataclasses`, `math`, `platform`, `queue` at module top but several are only used in extracted services
**File:** `hermes_cli/tui/app.py:15-24`
**Problem:** `import dataclasses`, `import enum`, `import math`, `import platform`, `import queue` appear unused in app.py after the service extraction. They survive from pre-split history.
**Fix:** `pyflakes hermes_cli/tui/app.py` to confirm, then remove unused imports — reduces cold-start cost.

### [LOW] CORE-37 `_KNOWN_SLASH_COMMANDS` shadow naming: module-level alias `_KNOWN_SLASH_COMMANDS` is imported from `app_constants` but never used inside `app.py`
**File:** `hermes_cli/tui/app.py:26`
**Problem:** `from hermes_cli.tui.app_constants import KNOWN_SLASH_COMMANDS as _KNOWN_SLASH_COMMANDS` — grep for `_KNOWN_SLASH_COMMANDS` shows zero non-import uses in `app.py`.
**Fix:** Delete the import line.

### [LOW] CORE-38 `app_utils._CPYTHON_FAST_PATH` is a frozen `False` constant — dead branch in `IOService.write_output`
**File:** `hermes_cli/tui/app_utils.py:15` + `services/io.py:164-173`
**Problem:** Constant is set to `False` and never reassigned. The `if _CPYTHON_FAST_PATH: ...` branch in `IOService.write_output` is permanently dead code. Comment above says "Always use call_soon_threadsafe" — confirms the constant is vestigial.
**Fix:** Delete `_CPYTHON_FAST_PATH` and the dead branch.

### [LOW] CORE-39 `state.py` has no module-level `_log` and no `except` blocks — but other files that swallow exceptions inside dataclass methods would have no logger. Document the convention.
**File:** `hermes_cli/tui/state.py`
**Problem:** Mostly fine today (no excepts), but if a future change adds an except block, there's no logger. The CLAUDE.md rule is that "every module that can raise must have `import logging; _log = ...`". Pre-emptively adding it costs nothing and prevents future swallows.
**Fix:** Add `import logging; _log = logging.getLogger(__name__)` at the top.

### [LOW] CORE-40 `app_constants.py` `KNOWN_SKILLS` is a mutable module-global `set[str]`
**File:** `hermes_cli/tui/app_constants.py:40-46`
**Problem:** A mutable module global guarded by a lock is correct but smells. The `get_known_skills()` returns a frozen snapshot — good. The mutable surface is preserved "for tests and older callers" but it's not clear which. Document the deprecation horizon.
**Fix:** Add a TODO/deprecation comment with target date; consider making it `_KNOWN_SKILLS` (private) once callers migrate.

### [LOW] CORE-41 `app.py:2272` `@work` (no args) on `_play_effects` runs as async-coro worker — but it's not exclusive and no group; concurrent TTE invocations possible
**File:** `hermes_cli/tui/app.py:2268-2276`
**Problem:** `_play_effects` lacks `exclusive=True` or `group="effects"`. Two rapid `/tte` triggers spawn two workers; the suspend lock (`_suspend_busy`) prevents simultaneous execution but the second worker still spins waiting for `play_effects_async` to return False.
**Fix:** Add `@work(exclusive=True, group="effects")`.

### [LOW] CORE-42 `compose()` reads `self._nameplate_name`, `_nameplate_effects`, etc. via getattr but they are set externally; no defaults declared in `__init__`
**File:** `hermes_cli/tui/app.py:848-855`
**Problem:** These attributes are set by `cli.py` before mount. If `cli.py` forgets one, `getattr(... default)` papers over it — silently using a stale/wrong default. Per the "fail loud" rule, these should be declared with explicit defaults in `__init__` and the cli should mutate them.
**Fix:** Declare `self._nameplate_name = "Hermes"` etc. in `__init__` and have `cli.py` set them by attribute.

---

## G. Misc concrete issues

### [MED] CORE-43 `handle_clear_tui` triggers `app.cli.new_session(silent=True)` from the event loop without a lock — can race with agent thread
**File:** `hermes_cli/tui/services/commands.py:246-285`
**Problem:** The /clear sequence runs on the event loop; `app.cli.new_session(silent=True)` mutates cli's session_id, conversation_history, etc. The agent thread, if running, can be mid-iteration on those structures. The `app._clear_animation_in_progress` flag guards against concurrent /clear, but not concurrent agent activity.
**Fix:** Either block /clear when `agent_running` (some commands already do this) or coordinate with the agent via a lock.

### [MED] CORE-44 `dispatch_key` uses `event.character` to detect Alt+$ but does not handle `character is None` for non-character keys uniformly
**File:** `hermes_cli/tui/services/keys.py:113-126, 536-545`
**Problem:** `if getattr(event, "character", None) == "$" and key.startswith("alt+")` works, but at line 536 `elif event.character is not None:` for browse-mode passthrough doesn't guard `event.character` having unexpected widths (control characters, multi-byte composed glyphs). A bracketed-paste paste character could route through and corrupt input.
**Fix:** Add `len(event.character) == 1 and event.character.isprintable()` guard at line 536.

### [LOW] CORE-45 `KeyDispatchService.dispatch_key` at line 167 logs at debug for focus probe but suppresses unrelated key handling
**File:** `hermes_cli/tui/services/keys.py:157-167`
**Problem:** If the focus probe raises a non-NoMatches exception, the log is at debug but the key handler then *falls through* to subsequent key paths. So Shift+X with a broken input widget may both attempt to dismiss banners AND fall into next handlers. Inconsistent.
**Fix:** Use `return` after the focus-probe exception log if Shift+X handling was intended to be the terminal action.

### [LOW] CORE-46 `BashService` `@work` adapter on app.py:1257 — no try/except in the body wrapper; `_exec_sync` exceptions propagate to Textual
**File:** `hermes_cli/tui/app.py:1257-1262`
**Problem:** The docstring acknowledges exclusive only cancels the Worker object, not the OS process. But the body `self._svc_bash._exec_sync(cmd, block)` is not wrapped in try/except. Textual logs worker exceptions but the project convention (CLAUDE.md "Exception handling" section) is that `@work(thread=True)` bodies must wrap top-level logic. The actual exception handling lives in `_svc_bash._exec_sync` itself — confirm there.
**Fix:** Mirror the pattern from `_run_startup` (line 1244-1252) which has explicit try/except + `logger.exception("_startup_fn crashed")`.

---

## H. Notable strengths

- `safe_call_from_thread` (services/_thread_utils.py) is the *correct* and concise canonical boundary; replaces dozens of ad-hoc try/except RuntimeError patterns and is enforced by the ILCFT-1 invariant gate.
- `AgentLifecycleHooks` uses `WeakMethod` for bound-method callbacks — defends against owner-leak through the registry, with explicit pruning on GC; the reentrancy guard (`_firing` set, `_deferred` deque) is sensible.
- Service registry (`register_service` / `shutdown_services`) replaces the prior hardcoded teardown list and iterates registry dict — robust against new services.
- `MotionService.register/unregister` correctly asserts main-thread; the budget+tier policy is well-factored away from individual animation engines.
- `io_boundary.safe_run` tracks live PIDs in `_live_child_pids` under `_pids_lock` and escalates SIGTERM → SIGKILL with bounded wait — this is the right shutdown discipline for subprocess workers.
- `SessionIndex.write` uses fcntl + tempfile + os.replace for atomicity, and combines it with an RLock for in-process coherence — a strong pattern that's rare to see done right.
