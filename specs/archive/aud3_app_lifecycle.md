# AUD3 — App + Lifecycle Audit (2026-05-18)

Branch: `feat/textual-migration` @ HEAD `01e6b7360`.
Filter: AUD2-AL (commit `5eacf2f2f`, merged `8f9010da3`) fully implemented; issues fixed there are skipped.
Scope: `app.py`, `app_utils.py`, `app_constants.py`, `session_manager.py`, `session_widgets.py`, `headless_session.py`, `pane_manager.py`, `state.py`, `messages.py`, `managed_timer_mixin.py`, `_timer_handle.py`, `services/lifecycle_hooks.py`, `services/sessions.py`, `io_boundary.py`, `perf.py`, `env.py`, `_mixin_check.py`.

---

## HIGH

### H-AL-1: `action_show_toast` does not exist — `resume_session` worker crash path raises `AttributeError` inside `call_from_thread`
- Location: `hermes_cli/tui/services/sessions.py:599-601`
  ```python
  safe_call_from_thread(
      self.app, self.app.action_show_toast, "Resume failed — see logs", "error"
  )
  ```
- Problem: `HermesApp` has no `action_show_toast` method (grep across `hermes_cli/tui/` returns this single reference). When `_handle_resume_command` raises, the except branch tries to surface the error via a non-existent method; `safe_call_from_thread` will then resolve `app.action_show_toast` to `AttributeError`. The outer `except Exception` is already past, so the resume failure is *silently dropped* — the user sees no toast and nothing in the logs beyond the original `_log.exception("resume_session worker crashed")`. The promised user-facing surface fails to fire.
- Fix sketch: replace `self.app.action_show_toast` with the canonical hint path used elsewhere: `self.app._flash_hint("Resume failed — see logs", 3.0, level=_FLASH_ERROR)`. Drop the unused `"error"` second positional. Either that or implement `HermesApp.action_show_toast` if a real toast widget exists (it does not currently).
- Test: `tests/tui/test_aud3_resume_failure_surfaces_flash.py::test_resume_failure_flashes_hint` — patch `cli._handle_resume_command` to raise, drive the worker via `safe_call_from_thread` shim, assert `feedback.flash` was called with the expected hint string. Fail (no flash) before fix; pass after.

### H-AL-2: `_guardrail_banners` and `_emitted_guardrail_keys` are never pruned across turns — per-session memory leak keyed by `(code, tool_call_id)`
- Location: `hermes_cli/tui/app.py:530-531` (init) + `app.py:1870-1893` (`show_guardrail_banner`).
- Problem: `_emitted_guardrail_keys: set[tuple[str, str]]` and `_guardrail_banners: dict[(str,str), TurnWarningBanner]` accumulate one entry per guardrail event for the life of the App. No turn-end hook clears them. After many turns, the dedupe set retains stale `tool_call_id`s and the banner dict still references already-detached `TurnWarningBanner` widgets, keeping them alive. The existing `_emitted_guardrail_keys.clear()` site mentioned in older memory entries (`9d9d02bd7`) appears to have been in the response engine; nothing in `lc_*` or `watch_agent_running` clears them now.
- Fix sketch: register a lifecycle hook on `on_turn_end_any` (priority 100) that clears both. The banners dict needs explicit `.remove()` calls first if any banner is still mounted (or rely on `OutputPanel.remove_children` during /clear). Add a `lc_reset_guardrail_banners` method on `LifecycleService` and wire via `wire_hooks`.
- Test: `tests/tui/test_aud3_guardrail_cleanup.py::test_guardrail_banners_cleared_on_turn_end` — fire two turns, each posting one `ToolGuardrailWarning`, assert `len(app._emitted_guardrail_keys) == 0` after second `on_turn_end_any`. Currently 2; would be 0 after fix.

### H-AL-3: `OutputJSONLWriter._row_count` not re-synced after rotation; subsequent writes ratchet rotation every line
- Location: `hermes_cli/tui/headless_session.py:88-103`
- Problem: `_rotate_locked` writes the ring contents (≤ `_MAX_ROWS` lines) and sets `self._row_count = len(self._ring)`. But `self._ring` is a `deque(maxlen=_MAX_ROWS)`; on first overflow the ring already holds exactly `_MAX_ROWS` lines. After rotation, `_row_count == _MAX_ROWS`. The next `write()` increments to `_MAX_ROWS + 1` and triggers another rotation — **every subsequent line rotates**, re-opening the file and re-writing the full ring. Catastrophic O(N²) disk write amplification on headless sessions emitting more than `_MAX_ROWS` lines.
- Fix sketch: change the post-rotation reset to `self._row_count = len(self._ring)` only when the ring is below `_MAX_ROWS`; if the ring is full, reset to a value that won't immediately re-trigger, e.g. `self._row_count = max(0, len(self._ring) - 1)` and bump `_MAX_ROWS` margin, OR rotate when `_row_count >= 2 * _MAX_ROWS` (true ring-buffer semantics, not "rotate to ring contents then immediately rotate again"). The cleanest fix: post-rotation, `self._row_count = 0` — the on-disk file now contains the ring snapshot, future writes are net-new.
- Test: `tests/tui/test_aud3_headless_writer_rotation.py::test_no_rotation_storm` — instantiate `OutputJSONLWriter` with `max_lines=4`, write 20 lines, assert rotation count ≤ 5 (one per 4 lines) via a spy on `_rotate_locked`. Currently fires ~16 times; fix brings it to ~4.

---

## MEDIUM

### M-AL-1: `watch_yolo_mode`, `watch_agent_running`, `watch_turn_tokens_out`, `watch_spinner_label`, `watch_browse_*`, `watch_fps_hud_visible` lack `_unmounting` guard — inconsistent with 14 other watchers
- Location: `hermes_cli/tui/app.py:1586, 1602, 1824, 2064, 2382, 2390, 2399`.
- Problem: Lines 2522-2608 systematically guard `_unmounting` for `watch_size`, `watch_compact`, `watch_status_compaction_progress`, `watch_voice_mode`, `watch_voice_recording`, `watch_attached_images`, `watch_clarify_state`, etc. The watchers above the forwarder block do not. They are mostly safe because they `query_one` (raises `NoMatches` post-teardown), but `watch_agent_running` fires `self.hooks.fire(...)` — `hooks.shutdown()` makes this a no-op, but the early code (mounts `TurnWarningBanner`, mutates `_active_streaming_blocks`) still runs against torn-down state. Inconsistent contract.
- Fix sketch: add `if self._unmounting: return` as the first statement of each of the seven watchers listed. Order does not matter; keep the existing logic unchanged.
- Test: `tests/tui/test_aud3_unmounting_guard_coverage.py::test_all_watchers_short_circuit_on_unmount` — use AST to enumerate `def watch_*` methods on `HermesApp` and assert each first statement (after docstring) is the standard guard `if self._unmounting: return`. Fails on those 7 today.

### M-AL-2: `watch_status_output_dropped`/`watch_status_output_pressure` mutate `threading.Event` from event-loop watcher — no thread marshalling, but cross-thread readers expect bool↔Event coherence
- Location: `app.py:2532-2542`.
- Problem: These reactives are written from the IO worker via `call_from_thread`, and the watcher (event-loop) mirrors them into `_io_dropped_event`/`_io_pressure_event`. The events are then read by **worker threads** in `services/io.py` (consumers of backpressure signals). The watcher runs after `_unmounting=True` (no guard, see M-AL-1) so a final transition can flip the Event after teardown began; the IO worker thread, which `cancel_all` SIGTERM'd, may already be gone. Mostly benign, but the Event reset on cleanup is never done — next process start sees the Event class default (clear), which is fine. Real issue: watcher fires without checking `_unmounting`, so the post-teardown `set()` is wasted work and may race with `WatchersService.shutdown()` if anyone listens.
- Fix sketch: add `if self._unmounting: return` and do not re-mirror the Event after teardown. Optional secondary fix: move the Event mirror into the IO consumer itself instead of an event-loop watcher round-trip (Event already lives in worker space; reactive mirror serves only the StatusBar).
- Test: `tests/tui/test_aud3_io_event_guard.py::test_dropped_event_not_set_after_unmount` — start app pilot, set `_unmounting = True`, fire `app.status_output_dropped = True`, assert `_io_dropped_event.is_set() is False`.

### M-AL-3: `_NotifyListener._handle` calls `self._on_event(json.loads(line))` which routes through `safe_call_from_thread` per-event — no backpressure on a flood of malformed/connected senders
- Location: `session_manager.py:443-475` + the `_on_event = lambda ev: _scft(app, on_event, ev)` wrapping at line 364.
- Problem: For each newline-delimited event on the socket, `_handle` submits one `call_from_thread`. A misbehaving peer sending thousands of events in a tight loop can flood Textual's call queue (asyncio task queue) faster than the event loop can drain, starving DOM updates and input handling. There is no rate cap, no batching, no per-peer fairness. The 4-worker `ThreadPoolExecutor` only parallelises socket reads — every parsed line still becomes a `call_from_thread`.
- Fix sketch: introduce a coalescing buffer inside `_handle` — accumulate up to N events or 50 ms, then `safe_call_from_thread(app, self._handle_batch, events)` once. Cap at e.g. 100 events/100 ms per connection. Drop excess with a single warning log.
- Test: `tests/tui/test_aud3_notify_listener_backpressure.py::test_event_flood_coalesced` — open a unix socket, write 500 events in <10 ms, observe `call_from_thread` is invoked ≤ N times where N << 500.

### M-AL-4: `SessionIndex.write` debounce timer not cancelled when app is unmounting between schedule and fire
- Location: `session_manager.py:99-117` (`write`/`_schedule_flush`) + `:129-148` (`teardown`).
- Problem: `write()` schedules `_track_timer(0.2, self._flush_index)` on the event-loop thread. Between schedule and fire, `app._unmounting = True` can flip; `_flush_index` will still run, complete its sync `_write_sync`, and try to `_pending_write_timer = None` — fine. But `teardown()` (called from `SessionsService.teardown`) iterates AFTER `app.shutdown_services` runs, and `_track_timer` in `app.on_unmount` does NOT sweep timers registered through SessionIndex separately. Actually `_track_timer` *does* register on `app._app_timers`, and the app's `for _h in _timers: _h.stop()` loop runs BEFORE `shutdown_services` (lines 1211-1217 in `on_unmount` come before `shutdown_services` at 1200). Wait — re-reading: `shutdown_services()` at line 1200, `_app_timers` sweep at 1211. So services teardown first, then timer sweep. SessionsService.teardown runs `index.teardown()`, which stops the timer correctly. Good. **Actual issue:** `_flush_index` body acquires the `_thread_lock` and writes; but the timer fires on the *event loop*, not a worker thread, and `_write_sync` does sync flock'd disk I/O on the event loop. On a slow filesystem (NFS, encrypted home), this stalls the event loop. The fix sketch already in code (`switch_to_session` does report stalls) is missing here.
- Fix sketch: route `_flush_index` body through `run_worker(thread=True)` so the flock'd sync write runs off the loop. Or measure elapsed and `_log.warning` over 10 ms, mirroring `switch_to_session: _rmw took %.1fms`.
- Test: `tests/tui/test_aud3_sessionindex_flush_thread.py::test_flush_index_off_loop` — patch `_write_sync` with a 100 ms sleep, fire the timer, assert event-loop responsiveness (a separate set_timer fires within budget).

### M-AL-5: `_emoji_reload_worker` can race with itself — two consecutive resizes can launch two concurrent workers writing `_emoji_cell_px`
- Location: `app.py:1112-1135`.
- Problem: `_maybe_reload_emoji` sets `self._emoji_cell_px = (cpw, cph)` *before* `run_worker` — preventing re-entry on the second resize for the same cell px. But if two resizes report different `(cpw, cph)` in quick succession (e.g. terminal does a 2-step resize), worker A is in flight when worker B is scheduled. The two `registry.reload_normalized` calls run concurrently; the registry internals may not be designed for parallel rebuilds. There is no lock and no `exclusive=True` group on the worker.
- Fix sketch: add `group="emoji-reload", exclusive=True` to the `run_worker` call so a new resize cancels the in-flight worker. Or hold a re-entry flag (`self._emoji_reload_in_flight: bool`) and skip the worker if already running, with the latest `(cpw,cph)` resumed at completion.
- Test: `tests/tui/test_aud3_emoji_reload_exclusive.py::test_resize_burst_cancels_prior_reload` — patch `registry.reload_normalized` with a 50 ms sleep + counter, fire two resizes 5 ms apart with different cell px, assert at most one worker completes.

### M-AL-6: `_pending_resize: events.Resize` held across debounce window — pins the event object (and through it, the screen reference) for 60 ms even when superseded
- Location: `app.py:584, 1107, 1141-1144`.
- Problem: Each `on_resize` overwrites `self._pending_resize = event`, but until the debounce fires the prior event is GC-collected only because the new assignment replaces the reference. Textual's `events.Resize` carries `size` (a `Size` value object) — small, but the event is unforwarded and holds an internal `_set_forwarded` lock. The note at line 1145 admits "`event` local ref is harmless — event object is short-lived" but does not address the case where `_flush_resize` reads `event.size` then immediately exits before the next debounce window. If `_unmounting` flips between `on_resize` and `_flush_resize` fires, the field is left non-None. A defensive `self._pending_resize = None` is already in `_flush_resize` — but not in `on_unmount`. Memory cost is negligible; **real concern**: the comment at line 1145 ("local ref is harmless") is wrong about lifetime — the comment can mislead future maintainers into thinking the event is *always* GC'd, when in fact `_pending_resize` survives until next resize or unmount.
- Fix sketch: add `self._pending_resize = None` to `on_unmount` (just before or after `_resize_timer` stop). Update or delete the misleading comment at line 1145.
- Test: `tests/tui/test_aud3_pending_resize_cleared.py::test_pending_resize_cleared_on_unmount` — trigger `on_resize`, immediately `await pilot.app._post_unmount()`, assert `app._pending_resize is None`.

### M-AL-7: `init_sessions` registers `_sessions_poll_timer` via raw `set_interval`, bypassing `_app_timers` registry — only stopped by name-based sweep in `on_unmount`
- Location: `services/sessions.py:106`.
- Problem: `set_interval` returns a Timer that is NOT added to `app._app_timers`. The named sweep in `app.on_unmount` (line 1201-1209) catches it because `_sessions_poll_timer` is in the hardcoded tuple — but if a future refactor renames the attr or adds a parallel sessions feature with its own poll, the sweep silently misses it. The pattern is inconsistent with `_anim_clock_h`, `_spinner_h` etc. which are also raw `set_interval` and rely on the same hardcoded tuple.
- Fix sketch: route through `_track_timer` so the handle lands in `_app_timers` automatically. For `set_interval` (recurring), add a parallel `_track_interval` helper if not present — currently `_TimerHandle.interval` exists (see `_timer_handle.py:57`) but is only used internally; expose `app._track_interval(...)` that returns the handle and stores it in `_app_timers`. Drop the named sweep tuple entirely.
- Test: `tests/tui/test_aud3_no_named_timer_sweep.py::test_all_named_sweep_timers_in_app_timers` — assert that every attr in the hardcoded tuple has a `app._app_timers` entry pointing to the same handle.

### M-AL-8: `_pending_exec` set via lambda capturing `session_id` — survives app teardown by design, but no fall-back if `on_unmount`'s `_exec()` raises `OSError` and `sys.exit(1)` is called before service teardown completes
- Location: `app.py:1261-1269` (on_unmount tail) + `services/sessions.py:275-278` (switch_to_session).
- Problem: `on_unmount` executes the deferred exec **last**, after `shutdown_services` and `_app_timers` sweep. But `_exec()` calls `os.execvp` which replaces the process — *any* remaining lifecycle cleanup never runs (e.g. unflushed log handlers, child subprocesses left running). If `execvp` raises `OSError` (executable missing, permission), the code does `sys.exit(1)`, again skipping the rest of `on_unmount`. This is correct execvp semantics, but two leaks can occur:
  - `_app_timers` already swept, but `LifecycleService.hooks` were shutdown; if a service teardown raises, the exec still fires from the `_pending_exec` branch, leaving a half-torn-down process state across the exec.
  - The `_pending_exec` callback captures `_sys.argv[0]` at definition time (in `switch_to_session`), which is correct, but if `_sys.argv[0]` is a relative path and CWD changes during teardown, `execvp` will fail. No guard.
- Fix sketch: resolve `_sys.argv[0]` to an absolute path at the time `_pending_exec` is constructed (`os.path.abspath(_sys.argv[0])`); fail-fast in `switch_to_session` if the resolved path is not executable. Log the resolved path before `app.exit()` so the post-mortem can confirm.
- Test: `tests/tui/test_aud3_pending_exec_absolute_path.py::test_execvp_uses_absolute_path` — capture the lambda body, assert it references an absolute path; patch `os.execvp` to record the argv0 and assert absoluteness.

### M-AL-9: `LifecycleService.lc_reset_turn_state` is the only hook without `**_` — fragile to future `fire("on_turn_start", reason="resume")` callers
- Location: `services/lifecycle_hooks.py:222-234`.
- Problem: Every other `lc_*` hook signature accepts `**_: object` or `**_: dict`. `lc_reset_turn_state(self) -> None:` will raise `TypeError: lc_reset_turn_state() got an unexpected keyword argument 'reason'` the moment any caller passes context. Today only `app.watch_agent_running` fires this transition with no kwargs, but future call sites are an unguarded silent error path (the hook fire catches Exception and logs, so the turn-start reset is **silently dropped** and the next turn starts with stale `_turn_tool_calls`, `_response_token_window`, etc.).
- Fix sketch: change signature to `def lc_reset_turn_state(self, **_: object) -> None:`. Document the contract in the AgentLifecycleHooks docstring that all `lc_*` callbacks MUST accept `**_`.
- Test: `tests/tui/test_aud3_hooks_signature_contract.py::test_all_lc_hooks_accept_kwargs` — AST-walk `services/*.py` for methods starting with `lc_` and assert each has `VAR_KEYWORD` param.

### M-AL-10: `dismiss_top_modal` swallows any exception from `dismiss_overlay()` and falls back via `_force_pop_and_refocus` — but does NOT clear `--modal-suppressed` on the new top
- Location: `app.py:735-746` (`dismiss_top_modal`) + `:748-766` (`_force_pop_and_refocus`).
- Problem: `_force_pop_and_refocus` calls `self.pop_modal(top)` which DOES clear suppression on the new top (line 721-725). Good. But when the original `dismiss_overlay()` raises, the catch logs a warning and CALLS `_force_pop_and_refocus(top)` — which calls `pop_modal`. `pop_modal` tries `self._modal_stack.remove(overlay)`; if the overlay already removed itself from the stack before raising (likely — `dismiss_overlay` typically pops first then refocuses), `pop_modal` swallows the `ValueError` and **never reaches the un-suppression code below**. Net result: predecessor stays `--modal-suppressed` and looks dimmed forever until the user opens and closes another modal.
- Fix sketch: in `pop_modal`'s `ValueError` branch, before `return`, also un-suppress whatever is now at the top: 
  ```python
  except ValueError:
      if self._modal_stack:
          try: self._modal_stack[-1].remove_class("--modal-suppressed")
          except Exception: ...
      return
  ```
- Test: `tests/tui/test_aud3_modal_suppression_recover.py::test_predecessor_uncovered_after_broken_dismiss` — push overlay A, push overlay B (A gets `--modal-suppressed`), make B's `dismiss_overlay` raise AND pre-remove from stack, call `dismiss_top_modal`, assert A no longer has `--modal-suppressed`.

### M-AL-11: `_register_lifecycle_hooks` iterates `_service_registry.values()` post-registration but registration timing is fragile — services constructed AFTER `_register_lifecycle_hooks` runs are silently skipped
- Location: `app.py:1793-1809` + `:618-666`.
- Problem: `_register_lifecycle_hooks` runs in `on_mount` (line 1090), after `__init__` has registered all services. Today this works. But the comment at line 1801 says "M-AL-4: drive from registry instead of hardcoded tuple — new services are covered automatically" — true only if those new services are registered before `on_mount` runs. Any service registered later (e.g. lazy MCP server bridge, a worktree post-init service) will silently skip `wire_hooks` and the user gets no warning. There is also no way to re-run `_register_lifecycle_hooks` against newcomers.
- Fix sketch: change `register_service` to **immediately** call `instance.wire_hooks(self.hooks)` if `hasattr(instance, "wire_hooks")` AND `self._lifecycle_hooks_wired` is True. Add a `_lifecycle_hooks_wired: bool = False` field, set to True at the end of `_register_lifecycle_hooks`. Late registrations then wire on the spot.
- Test: `tests/tui/test_aud3_late_service_hooks_wired.py::test_late_service_wire_hooks_called` — after pilot mount, register a fresh service with a `wire_hooks` method, assert it was invoked exactly once.

### M-AL-12: `LifecycleService.lc_clear_streaming_blocks` clears `_active_streaming_blocks` dict but does not decrement `_streaming_tool_count` reactive
- Location: `services/lifecycle_hooks.py:260-271`.
- Problem: At turn end, the dict is cleared. The reactive `_streaming_tool_count` (used by StatusBar to show "N streaming" badge) is bumped elsewhere via `_svc_tools.remove_streaming_tool_block` and friends. If a turn ends with the dict still holding entries (e.g. agent crashed mid-stream, abort path), the dict is cleared but `_streaming_tool_count` retains its non-zero value until the next turn explicitly resets it. The badge lingers.
- Fix sketch: after `app._active_streaming_blocks.clear()`, set `app._streaming_tool_count = 0`. Or move the dict ownership to `_svc_tools` and have it manage both atomically.
- Test: `tests/tui/test_aud3_streaming_count_reset.py::test_lc_clear_streaming_blocks_resets_count` — seed `_active_streaming_blocks` with 3 entries and set `_streaming_tool_count = 3`, fire `on_turn_end_any`, assert `_streaming_tool_count == 0`.

---

## LOW

### L-AL-1: `_lag_logger` module-level handler race comment claims "GIL atomic" — true on CPython only, not PyPy/Jython; also misleading because the duplicate-handler case is silently tolerated
- Location: `app_utils.py:18-40`.
- Problem: Comment says "GIL makes the _LAG_HANDLER assignment atomic on CPython". Comment is right but the audit hook (no double-init guard) is documented as "benign". Two concurrent first calls add two handlers; each subsequent log writes twice. Not a leak, but a forever-doubled diagnostic noise floor that's invisible because the file just gets duplicate lines.
- Fix sketch: use `threading.Lock` around the lazy init. The cost is one lock acquisition on first call. Or rely on `logging.getLogger`-side handler-dedup via a sentinel attr `_lag_logger._hermes_handler_added`.
- Test: `tests/tui/test_aud3_lag_logger_singleton.py::test_concurrent_first_call_single_handler` — race two threads into `_log_lag`, assert `len(_lag_logger.handlers) == 1`.

### L-AL-2: `_FORBIDDEN_PATH_CHARS` in `io_boundary.py` includes `&` and `|` — over-rejects valid Unix filenames
- Location: `io_boundary.py:79`.
- Problem: `_FORBIDDEN_PATH_CHARS = {';', '|', '&', '$', '`', '\n', '\r', '\x00'}` is used for both URL-derived paths AND user-supplied paths (via `_validate_path`). `|` and `&` are legal in POSIX filenames (e.g. `Q&A.md`); rejecting them on filesystem paths is a false positive. The set is intentionally strict for shell-quoting safety but `_validate_path` doesn't pass paths to a shell.
- Fix sketch: split into `_FORBIDDEN_SHELL_CHARS` (the current set) used only by URL/file-scheme validation, and `_FORBIDDEN_FS_CHARS = {'\x00', '\n', '\r'}` used by `_validate_path`. Document the distinction.
- Test: `tests/tui/test_aud3_io_validate_path_ampersand.py::test_q_and_a_md_path_allowed` — assert `_validate_path("Q&A.md")` does not raise; today it does.

### L-AL-3: `OutputJSONLWriter._fp = open(...)` in `__init__` runs sync I/O on the event loop if a SessionsService init happens to construct one there
- Location: `headless_session.py:40`.
- Problem: `allow-sync-io: long-lived writer, headless only` comment is correct for the headless path. But `HeadlessSession` is also referenced from the foreground app's session-resume path (indirectly via `OutputJSONLWriter` reads). The mkdir + open could stall the event loop on slow FS.
- Fix sketch: defer the `open` to first `write` call, OR document that constructor must be called from a worker thread for foreground use cases. Today the contract is unclear.
- Test: documentation-only; no code test.

### L-AL-4: `_NotifyListener._stop` joins thread for 1 s then `executor.shutdown(wait=False)` — in-flight `_handle` workers can outlive the listener and write to a closed socket
- Location: `session_manager.py:391-403`.
- Problem: `wait=False` lets workers continue running on already-closed connections. They catch `OSError` on `conn.recv`/`conn.close` (lines 469-475), so this is OK in practice — but `_on_event` may still fire `safe_call_from_thread` after `app._unmounting=True`. The marshalled callback then runs on a torn-down app. `handle_session_event` is best-effort with `NoMatches` catch, so safe — but there is no clean shutdown signal to the executor.
- Fix sketch: add `self._executor.shutdown(wait=True, timeout=2.0)` (Python 3.9+). Or set a flag checked at the top of `_handle` to early-exit when stop is in progress.
- Test: `tests/tui/test_aud3_notify_listener_no_post_stop_callback.py::test_no_callback_after_stop` — race a `conn.sendall` with `.stop()`, assert `on_event` not called more than once after stop.

### L-AL-5: `KNOWN_SLASH_COMMANDS` snapshot computed at import time — if `COMMAND_REGISTRY` mutates at runtime (plugins, dynamic registration), the snapshot is stale
- Location: `app_constants.py:29`.
- Problem: `KNOWN_SLASH_COMMANDS` is a `frozenset` computed at module import. Comment notes the live-registry path for submit-time gates, but tests and unknown-command guards use the snapshot. If a plugin registers a new slash command after TUI start, it stays as "unknown" forever.
- Fix sketch: convert to a function `get_known_slash_commands() -> frozenset[str]` that builds on demand. Or expose a `refresh_known_slash_commands()` parallel to `refresh_known_skills()`.
- Test: documentation; add a contract test that a freshly-registered command appears in the public accessor.

### L-AL-6: `RegistrationHandle` dataclass has private fields (`_transition`, `_id`) but is a public return value — public/private contract muddled
- Location: `services/lifecycle_hooks.py:42-45`.
- Problem: Callers receive a `RegistrationHandle` and pass it to `unregister`. They cannot inspect anything (everything is `_`-prefixed) — fine for opacity, but `dataclass(frozen=False)` is the default, so the values can be mutated by accident, breaking unregister.
- Fix sketch: `@dataclass(frozen=True)` to make handles immutable. No call-site changes.
- Test: `tests/tui/test_aud3_registration_handle_immutable.py::test_handle_frozen` — `handle._id = 5` raises `FrozenInstanceError`.

### L-AL-7: `_int_or_none` in `pane_manager.py:402` accepts any truthy non-int — passes string/list silently, raising later inside `int()`
- Location: `pane_manager.py:402-403`.
- Problem: `return int(v) if v is not None else None` — if `v == ""` or `v == "abc"`, `int(v)` raises `ValueError`. The caller (`__init__`) doesn't catch it, so a malformed config blob kills app construction with an opaque traceback far from the source.
- Fix sketch: wrap in `try/except (TypeError, ValueError)` returning `None` and `_log.warning("pane_manager: ignoring non-integer override %r", v)`.
- Test: `tests/tui/test_aud3_pane_manager_bad_override.py::test_string_default_left_w_falls_back` — pass `cfg={"layout_v2": {"default_left_w": "wide"}}`, assert no exception and `_left_w_override is None`.

### L-AL-8: `send_notification` in `session_manager.py:478-488` does not set `SO_REUSEADDR`/`SO_REUSEPORT` and does not handle `EAGAIN` from non-blocking peer
- Location: `session_manager.py:478-488`.
- Problem: `sock.settimeout(1.0)` is fine for connect; `sendall` on a slow listener can stall up to 1 s. The peer is presumed to drain quickly — but a busy session with a 4-worker executor at saturation will not. Returns False on any `OSError`, swallowing the actual cause; the caller (HeadlessSession `_on_complete`) gets no signal beyond a generic warning.
- Fix sketch: return a tagged result (enum or tuple) so the caller can distinguish "no listener" from "listener busy" and adjust retry logic.
- Test: documentation-only.

### L-AL-9: `LifecycleService.lc_chevron_done_pulse` schedules a timer via `app._track_timer` but does not track the returned handle — early stop impossible
- Location: `services/lifecycle_hooks.py:298-302`.
- Problem: The 0.4 s pulse-clear timer is registered in `app._app_timers` so it gets swept on unmount. Good. But during normal operation, if a new turn starts in <0.4 s and the chevron is reset to `--phase-stream`, the pending lambda will fire and call `set_chevron_phase("")` — overwriting the new phase. The hook fires immediately at turn-end; a fast user can submit again before the timer fires.
- Fix sketch: store the handle in a service-local field and stop it at the top of the lambda. Or check `app.agent_running` inside the timer body before clearing.
- Test: `tests/tui/test_aud3_chevron_pulse_no_clobber.py::test_pulse_does_not_override_active_phase` — fire `on_turn_end_success`, then within 0.4 s set `set_chevron_phase("--phase-stream")`, advance 0.5 s, assert phase is still `--phase-stream`.

### L-AL-10: `_HermesScreen._forward_event` swallows generic `Exception` from `get_widget_at` — silently drops right-click forwarding on any error
- Location: `app.py:226-228`.
- Problem: `except Exception` with comment `# il-ex-1-exempt: ... right-click forward dropped this event, next click retries` is defensible (right-click is best-effort), but it masks bugs in `get_widget_at` (e.g. an unmounted widget tree). Worth narrowing.
- Fix sketch: catch specifically `(NoMatches, RuntimeError, AttributeError)`; let other errors propagate. The `AttributeError` covers `event.x/event.y` if event is malformed.
- Test: assert a forced `ValueError` inside `get_widget_at` propagates (today swallowed).

### L-AL-11: Dead/unused — `SpawnError` class
- Location: `io_boundary.py:107-108`.
- Problem: Docstring says "Reserved for Phase C+. Dead code — never instantiated in Phase A/B." Grep confirms no instantiations. Phase C tracker is not in any open spec — the placeholder is dead weight.
- Fix sketch: delete the class. If a future phase needs it, re-add with a real call site. Saves a no-op import and removes a maintenance liability.
- Test: `tests/tui/test_aud3_no_spawnerror.py::test_spawnerror_removed` — assert `not hasattr(io_boundary, "SpawnError")`.

---

## Summary

- **HIGH (3)**: H-AL-1 silent resume-failure (missing `action_show_toast`), H-AL-2 guardrail banner dict leak across turns, H-AL-3 headless writer rotation storm (O(N²) disk I/O).
- **MEDIUM (12)**: 7 inconsistent `_unmounting` guards (M-AL-1), Event mirror post-teardown (M-AL-2), NotifyListener flood (M-AL-3), SessionIndex flush on event loop (M-AL-4), emoji reload race (M-AL-5), pending_resize cleanup (M-AL-6), poll timer not in `_app_timers` (M-AL-7), `_pending_exec` argv0 absolute (M-AL-8), `lc_reset_turn_state` missing `**_` (M-AL-9), broken modal-suppression recovery (M-AL-10), late service hooks not wired (M-AL-11), `lc_clear_streaming_blocks` doesn't reset count (M-AL-12).
- **LOW (11)**: lag logger lock (L-AL-1), forbidden path chars over-strict (L-AL-2), headless writer sync I/O contract (L-AL-3), notify listener executor wait (L-AL-4), KNOWN_SLASH_COMMANDS staleness (L-AL-5), RegistrationHandle frozen (L-AL-6), `_int_or_none` swallows ValueError (L-AL-7), send_notification result tagging (L-AL-8), chevron pulse clobbering (L-AL-9), `_HermesScreen._forward_event` narrow except (L-AL-10), `SpawnError` dead class (L-AL-11).

Notes:
- AUD2-AL items not re-opened (already implemented in `5eacf2f2f`/merged `8f9010da3`): H-AL-{1,2,3}, M-AL-{1..12}, L-AL-{1..8}. AUD3 IDs do not collide because AUD2-AL closed its set — these are new findings under the same prefix as requested.
- Concept doc freeze observed: no new clause / vocabulary proposed.
- Convergence: app/lifecycle surface remains in scope until 14-day quiet after the 2026-05-11 lift; AUD3 is part of ongoing closure, not a freeze breach.
