# AUD3 — Services + Skin/Theme Audit (2026-05-18)

Scope: `hermes_cli/tui/services/` (minus `tools.py`, `plan_sync.py`, `feedback.py`, `io.py` — covered elsewhere), `theme_manager.py`, `skin_loader.py`, `hermes.tcss`, `build_skin_vars.py`, `color_utils.py`, `types/`, `workspace_tracker.py`, `browse_minimap.py`, `_browse_types.py`, `browse_types.py`, `constants.py`, `emoji_registry.py`, `guardrail_signal.py`, `resize_utils.py`, `stall_level.py`, `desktop_notify.py`, `execute_code_block.py`, `write_file_block.py`, `plan_types.py`, `state.py`.

Branch `feat/textual-migration`, HEAD `01e6b7360`. AUD2-SV (`c125ce294`) issues skipped.

Counts: 4 HIGH / 11 MED / 9 LOW = 24.

---

## HIGH

### H-SK-1 — `WatchersService.start_workspace_tracker`: success path never flashes hint, but error fallback flashes `_flash_hint`. Worker thread calls `app._flash_hint` directly without `safe_call_from_thread` — line ⊥ wrap only on outer `try`
**Location:** `hermes_cli/tui/services/watchers.py:89`
**Problem:** Inside `start_workspace_tracker` (runs in `@work(thread=True)` from `app.py:1046`), the fallback branch calls `_scft2(self.app, self.app._flash_hint, …)` correctly. But `start_workspace_tracker` is also invoked from worker, and if the *outer* `try` succeeds (success path), `_scft` is the only marshalled call — that's fine. **The real issue:** `start_workspace_tracker` does NOT wrap its top-level body in a try/except logger (no outer `_log.exception` for worker-thread crashes). The `except Exception` block at L77 catches `WorkspaceTracker` construction failures only; any failure in `_sp.check_output`-decoding (e.g. `UnicodeDecodeError` on non-utf8 git root) escapes the worker silently per CLAUDE.md rule on `@work(thread=True)` bodies.
**Fix sketch:** Wrap the entire `start_workspace_tracker` body in one outer `try: … except Exception: _log.exception("start_workspace_tracker worker crashed")`. Same pattern as `_run_git_poll_body` (L155-173).
**Test:** Mock `_sp.check_output` to raise `UnicodeDecodeError`; assert `_log.exception` invoked with `"start_workspace_tracker worker crashed"` (or whatever name); assert tracker is None/non-git fallback.

### H-SK-2 — `ThemeService` has no `teardown()`; worker-thread `refresh_skin_consumers` deferred via `call_after_refresh` can fire post-shutdown
**Location:** `hermes_cli/tui/services/theme.py:144` (ThemeService class), `_refresh_runtime_skin_consumers` L189-199
**Problem:** ThemeService inherits `AppService.teardown` no-op default. `_refresh_runtime_skin_consumers` schedules `self.app.call_after_refresh(self._do_refresh_runtime_skin_consumers)`. Between the schedule call and Textual draining the queue, if `on_unmount` fires (e.g. fast app.exit() during a hot-reload), `_do_refresh_runtime_skin_consumers` runs against widgets being unmounted. Each `app.query(...)` raise hits the per-block `except Exception` (good) but a partial walk leaves `_skin_consumers` half-walked — module-level state outlasts the app. Combined with `_auto_clear_token` (L164) and `_flash_timer` (L162) which are set but never explicitly cancelled in teardown.
**Fix sketch:** Add `def teardown(self): self._auto_clear_token = None; self._flash_timer = None` and document that the *module-level* `_skin_consumers` list is intentionally process-lifetime. Also call `_theme_manager.stop_hot_reload()` from ThemeService.teardown rather than from `app.on_unmount` (consolidate ownership).
**Test:** Construct ThemeService stub, set `_auto_clear_token` to a Mock with `.stop()`; call teardown; assert no AttributeError and that no further `_do_refresh_runtime_skin_consumers` fires after teardown (use a sentinel flag).

### H-SK-3 — `workspace_tracker.WorkspaceTracker._session_meta` grows unbounded
**Location:** `hermes_cli/tui/workspace_tracker.py:108,137,196` (and other writers)
**Problem:** `_session_meta` is a `dict[str, _SessionMeta]` keyed by path. `record_write` and `set_complexity` insert entries. Nothing ever evicts entries — deletions of tracked files leave stale entries forever. In long sessions with many touched files (think: agent generating many test files in /tmp), the dict grows without bound. `apply_snapshot` only rebuilds `_entries` (the visible row set) but leaves `_session_meta` intact. `clear_complexity_memo()` clears the LRU but not `_session_meta`.
**Fix sketch:** Cap `_session_meta` (`OrderedDict` with FIFO eviction at e.g. 512 entries) OR prune in `apply_snapshot` to keys present in the new snapshot (with a configurable grace count for un-tracked-but-recent writes). Document choice in concept doc.
**Test:** Add 1000 paths via `record_write`; assert `len(tracker._session_meta) <= 512`; assert the most recent N keys are preserved.

### H-SK-4 — `hermes.tcss` declares `$shimmer-dim` and `$spinner-shimmer-dim` both at `#555555` — duplicate declaration leaves consumers to chance which they read
**Location:** `hermes_cli/tui/hermes.tcss:124,129`
**Problem:** `$shimmer-dim: #555555;` (L124, canonical TOK-11 token) and `$spinner-shimmer-dim: #555555;` (L129, deprecated) are both declared literally. `spinner.py:105` reads via `_cvars.get("shimmer-dim") or _cvars.get("spinner-shimmer-dim", "#555555")` — this is correct ONLY because the alias resolution lives in `theme_manager.validate_skin_payload` (TOK-11 L208). But the TCSS declarations both default to the same hex; if a skin sets only `spinner-shimmer-dim: …`, then `validate_skin_payload` writes `shimmer-dim` from the alias (L209), and `tick_spinner`'s `_cvars.get("shimmer-dim")` resolves correctly. Conversely, if a skin sets ONLY `shimmer-dim: …`, the deprecated TCSS literal `$spinner-shimmer-dim: #555555` overrides anywhere TCSS selectors still use `$spinner-shimmer-dim` — but a grep of `hermes.tcss` for `$spinner-shimmer-dim` returns *only its declaration site*. The declaration is dead in CSS land (only `Python via _cvars.get("spinner-shimmer-dim")` reads it as a fallback). **Dead TCSS declaration** that shadows the canonical token.
**Fix sketch:** Either delete `$spinner-shimmer-dim` from hermes.tcss (rely on COMPONENT_VAR_DEFAULTS alias) OR change its declaration to `$spinner-shimmer-dim: $shimmer-dim;` — but per `reference_single_level_css_var.md` single-level `$var: $var` refs silently fall back to `#00d7ff`, so prefer deletion. Verify `spinner.py:105` still resolves via COMPONENT_VAR_DEFAULTS.
**Test:** Mount app, omit `spinner-shimmer-dim` from skin overrides; assert `_cvars["shimmer-dim"]` == declared default; assert `_cvars["spinner-shimmer-dim"]` resolves via alias path.

---

## MED

### M-SK-1 — `SessionsService.switch_to_session`: `agent.interrupt()` runs on event loop without timeout; long agent interrupts can stall execvp
**Location:** `hermes_cli/tui/services/sessions.py:259-267`
**Problem:** `switch_to_session` calls `_set_active` synchronously via `idx._rmw(_set_active, sync=True)` (M-AS-6 already warns >10ms). After RMW it stops the notify listener and poll timer, then calls `self.app.exit()`. Before exit, `hooks.fire("on_session_switch", target_id=session_id)` (L273) runs `lc_session_switch_cleanup` which calls `app.cli.agent.interrupt()`. `agent.interrupt()` has no documented bound — if the agent thread is blocked on a long subprocess, the interrupt call may not return promptly. No timer/timeout guards the hook fire. Worst case: user presses Alt+2 to switch session, app is wedged for many seconds before execvp.
**Fix sketch:** Bound `agent.interrupt()` in `lc_session_switch_cleanup` (L640-645) with a `threading.Timer` watchdog OR call interrupt asynchronously and proceed with execvp anyway (the new process will not inherit the agent thread).
**Test:** Mock `app.cli.agent.interrupt` to block on `time.sleep(5)`; assert `lc_session_switch_cleanup` returns within ~100ms.

### M-SK-2 — `CommandsService._revert_timers` race: list mutation from inside the timer callback without lock
**Location:** `hermes_cli/tui/services/commands.py:550-559,795-804`
**Problem:** `self._revert_timers.append(_h)` (L559, L804) is called on the event loop. The revert callback also runs on the event loop and removes via `self._revert_timers.remove(_sdf_handle[0])` (L550). Single-thread serial access is fine — but `teardown()` (L53-60) iterates `_revert_timers` and calls `.stop()` on each. If teardown runs while a revert is firing, `.remove(...)` on a list being iterated → `ValueError` swallowed. Subtle, but the broader issue is the `_revert_timers` list still has dead entries that never get removed when the timer is stopped by teardown (not by revert).
**Fix sketch:** In `teardown`, call `_t.stop()` then reassign `self._revert_timers = []` (already done L60). But the inner callback may still fire if Textual's timer machinery queues a final tick; protect with `if getattr(app, "_unmounting", False): return` (already done L546). OK in practice; document why race is benign in a one-line comment.
**Test:** Schedule 2 reverts, call teardown; assert no exception and `_revert_timers == []`.

### M-SK-3 — `MotionService.set_reduced_motion` writes `app._reduced_motion` from any caller thread without thread-marshal guard
**Location:** `hermes_cli/tui/services/motion.py:80-105`
**Problem:** `set_reduced_motion` writes `self._reduced_motion = enabled` (L87) and `app._reduced_motion = enabled` (L91) and `app.add_class("reduced-motion")` (L96). Unlike `register`/`unregister` (which raise `RuntimeError` if off-loop), `set_reduced_motion` has NO thread-marshal guard. `add_class` and `post_message` are event-loop-only APIs (Textual 8.x). Callers (`commands.py:466`) currently invoke on event loop, but the symmetry violation is a footgun.
**Fix sketch:** Add `if threading.current_thread() is not threading.main_thread(): raise RuntimeError("MotionService.set_reduced_motion must be called from the event loop thread")` at L81, matching `register`/`unregister`.
**Test:** Call from a `threading.Thread`; assert RuntimeError.

### M-SK-4 — `theme.py:166-169` registers animation skin consumers at first construction; second ThemeService construction (test fixtures) double-registers
**Location:** `hermes_cli/tui/services/theme.py:166-169`
**Problem:** `ThemeService.__init__` calls `_animation._register_animation_skin_consumers()` unconditionally. This is documented as "first-construction hook" but the function isn't gated — it relies on `register_skin_consumer`'s dedup logic. Dedup uses equality on bound methods (L91), but module-level callables like `_clear_rich_to_hex_cached` are stored *strongly* (L86). On second ThemeService construction, `register_skin_consumer(_clear_rich_to_hex_cached)` walks the list and matches by `entry == cb` — but if the previous entry was a `WeakMethod` for a different `_animation` import path, it could miss. The bigger problem: tests that instantiate ThemeService multiple times leak duplicate registrations forever.
**Fix sketch:** Gate via module-level `_animation_consumers_registered: bool` in `animation.py::_register_animation_skin_consumers`. Idempotent guard.
**Test:** Call `_register_animation_skin_consumers` twice; assert `_skin_consumers` length unchanged.

### M-SK-5 — `theme_manager.start_hot_reload` watcher thread reads `self._source_path` under lock but does work *without* lock — racey path swap can spawn duplicate hot-reload payloads
**Location:** `hermes_cli/tui/theme_manager.py:889-925`
**Problem:** `_watch_loop` holds `_source_lock` only at L897-898 to read `path`, then performs `_is_changed(path)` and `load_skin_full(path)` without re-locking. If between snapshot and `_apply_hot_reload_payload` arrival, `_swap_source` rebinds to a new path, the watcher dispatches stale `path` content. `_apply_hot_reload_payload` checks `current_source != path` at L935-941, which mitigates — good. But the watcher could also be reading file bytes after the file was deleted/renamed by `_swap_source`; `_is_changed` catches `OSError` (L904) which is correct. The narrower issue: `_is_changed` walks ITS OWN write to `_source_digest` under `_source_lock` (L853-857), but `load_skin_full` is a SECOND file read outside the lock. Two reads → can race a writer mid-file (partial file → SkinError, swallowed at L912 — OK).
**Fix sketch:** Acceptable as-is given `_apply_hot_reload_payload` epoch check; add a comment at L909 explaining why double-read is safe (atomic file replace is the writer contract).
**Test:** Already covered by `_apply_hot_reload_payload` skipping when `current_source != path`.

### M-SK-6 — `theme.py::refresh_skin_consumers` swallows per-callback errors at WARNING but does NOT prune the failing callback from the registry — repeated failures spam logs every skin change
**Location:** `hermes_cli/tui/services/theme.py:134-141`
**Problem:** A consumer that consistently raises (e.g. stale closure referencing a destroyed widget) logs `_log.warning("skin consumer %r failed; skipping", cb, exc_info=True)` on every skin swap. No pruning. In dev iteration where the user hot-reloads skin frequently, this floods the log with the same traceback dozens of times.
**Fix sketch:** Track consecutive failures per-callback (small dict keyed by id(cb)), prune after N consecutive failures. Or move to one-shot semantic: a failing consumer is removed from `_skin_consumers` after the warning.
**Test:** Register a callback that raises; call `refresh_skin_consumers` twice; assert only one warning logged.

### M-SK-7 — `LifecycleService.fire`: bound `_Registration` priority sort is not stable for ties — `(priority, reg_order)` is sortable, but `_Registration` includes unhashable `_cb_ref`
**Location:** `hermes_cli/tui/services/lifecycle_hooks.py:48-55,117`
**Problem:** `_Registration` is `@dataclass(order=True)` — all fields participate in comparison. `_cb_ref` is `field(compare=False)` (L53) — good. `_owner_id` is `field(compare=False)` (L54) — good. So only `(priority, reg_order, name)` compare. Sort is stable by `name` if priority+reg_order tie — but reg_order is a monotonic counter so ties are impossible. **No bug; flag is unnecessary**. WAIT: actually, `_Registration.__lt__` includes `name` in comparison if priority+reg_order tie. Names are strings; comparison is fine. Lower priority: re-examine whether `name` should also be `compare=False` so sort is purely insertion-order on ties. Minor.
**Fix sketch:** `name: str = field(compare=False)` — keep purely insertion-order semantics; current behaviour accidental-correct.
**Test:** Two registrations with same priority but different names; assert insertion-order preserved.

### M-SK-8 — `clipboard.py:55-57` PromptToolkitClipboardService inherits `_probe_executor` from base `__init__`, but never closes it; in non-Textual flows base teardown is not called
**Location:** `hermes_cli/tui/services/clipboard.py:43-47,174-186`
**Problem:** `PromptToolkitClipboardService.__init__` calls `super().__init__()` which spawns two `ThreadPoolExecutor` instances. No `teardown` override; the promptkit-side caller is responsible for calling `.close()` or `.teardown()`. If the prompt_toolkit shell exits without calling these, the executors live until interpreter exit. Daemon vs non-daemon: `ThreadPoolExecutor`'s threads are daemon by default in 3.9+, so process exit still works — but `atexit` will wait briefly. Minor leak in tests.
**Fix sketch:** Document the lifecycle expectation in `PromptToolkitClipboardService.__init__` docstring OR override `__init__` to lazy-create executors only when `_spawn` is first called.
**Test:** N/A behavioral; doc-only.

### M-SK-9 — `services/__init__.py` does NOT export `ClipboardService` / `TextualClipboardService` / `FeedbackService` / `IOService` despite `register_service("_svc_clipboard", TextualClipboardService(self))` in app.py
**Location:** `hermes_cli/tui/services/__init__.py:1-21`
**Problem:** `__all__` and imports omit `TextualClipboardService`, `FeedbackService`, `IOService`. Callers must import from `.clipboard`, `.feedback`, `.io` directly. The asymmetric surface is the kind of thing CLAUDE.md Rule 11 catches — pick consistency. Not a bug per se; reflects accumulated drift.
**Fix sketch:** Add the three to `__init__.py`'s imports and `__all__`, OR document why they're excluded (e.g. avoid circular imports — verify with a smoke import).
**Test:** `from hermes_cli.tui.services import TextualClipboardService` succeeds.

### M-SK-10 — `WatchersService.on_compact` (L302-330): three nested broad `except Exception: pass` (with intentional_fire_and_forget comments) — but on chevron failure, `app._svc_spinner.set_chevron_phase` not retried, leaving chevron stuck in wrong phase indefinitely
**Location:** `hermes_cli/tui/services/watchers.py:314-330`
**Problem:** Chevron update at L315-318 has `except Exception: pass` justified as "next render redraws". But `chev.update("❯" if value else "❯ ")` is the only entry-point for compact-chevron sync. If `query_one("#input-chevron")` succeeds but `chev.update()` raises (e.g. during a TCSS reflow), the chevron retains the prior value forever — no subsequent compact-toggle attempts re-trigger this path. Same pattern for `set_class(value, "--compact")` (L322-325) and `sync_compact_visibility()` (L328-330).
**Fix sketch:** Narrow the swallow to `NoMatches` (transient mount race) and let other exceptions log + propagate. Or schedule a `call_after_refresh` retry on broad except.
**Test:** Patch `chev.update` to raise once; assert chevron is repaired via next watcher fire (after fix).

### M-SK-11 — `ContextMenuService.paste_into_input`: `_paste_done` flag is racey if user issues two paste events within 50ms
**Location:** `hermes_cli/tui/services/context_menu.py:352-388`
**Problem:** `paste_into_input` sets `self._paste_done = False`, schedules a 50ms `_show_checking` timer, and submits `_svc_clipboard.read_text(self._paste_text_into_input)`. If user invokes paste twice rapidly (e.g. double-click in context menu), both `read_text` callbacks fire — first one flips `_paste_done = True` and pastes; second arrives later and pastes again. The `_show_checking` timer is checked once with `if not self._paste_done` — no per-invocation discrimination.
**Fix sketch:** Add an int generation counter `self._paste_gen += 1` snapshot in the timer closure; only flash if generation matches at fire time.
**Test:** Two rapid paste calls; assert second paste's "checking…" hint doesn't fire after first paste completes.

---

## LOW

### L-SK-1 — `plan_types.py:14-23` `auto` is imported but not used; `StrEnum` Python <3.11 fallback is dead (project requires 3.12+)
**Location:** `hermes_cli/tui/plan_types.py:13,17-23`
**Problem:** `from enum import auto` unused. The `try: from enum import StrEnum except ImportError` fallback is for Python <3.11; the project requires 3.12+. Dead branch + dead import.
**Fix:** Remove `auto` import; remove try/except, import `StrEnum` directly.

### L-SK-2 — `services/_thread_utils.py:33` `except RuntimeError` (`il-ex-1-swallow`) — `_log.debug` only; would benefit from differentiating "app shutdown" from "wrong loop" RuntimeErrors
**Location:** `hermes_cli/tui/services/_thread_utils.py:31-37`
**Problem:** `RuntimeError` from `call_from_thread` is over-broad. Textual raises both for shutdown and for "no active App". The dropped call is silently OK for shutdown; for "no active App" (e.g. unit-test stub), the silent drop hides a real bug.
**Fix:** Inspect `str(exc)` and route to warning if substring not in known shutdown messages.

### L-SK-3 — `theme.py::SPINNER_FRAMES` dict is module-level but `_refresh_branding` calls `app._spinner_idx = 0` directly — circular dependency: spinner index is owned by SpinnerService but mutated from ThemeService
**Location:** `hermes_cli/tui/services/theme.py:351-352`
**Problem:** `app._spinner_idx = 0` writes a SpinnerService-owned attribute from inside ThemeService. SpinnerService reads `app._spinner_idx` in `next_spinner_frame` (spinner.py:180). The cross-service mutation bypasses any future refactor that moves the index off `app`.
**Fix:** Add `SpinnerService.reset_frame_index()` and call it: `self.app._svc_spinner.reset_frame_index()`.

### L-SK-4 — `hermes.tcss:425` TODO comment for `rev-search-accent` per A4 tier rule, but no token defined in COMPONENT_VAR_DEFAULTS
**Location:** `hermes_cli/tui/hermes.tcss:425-426`
**Problem:** Comment promises future work; `HermesInput.--rev-search { border-left: wide white; }` is a literal `white` keyword. Either define `$rev-search-accent` in `COMPONENT_VAR_DEFAULTS` + add `@skin-optional` declaration in tcss, or remove the TODO.
**Fix:** Add the token or delete the TODO comment.

### L-SK-5 — `workspace_tracker.py:447` `from functools import lru_cache as _lru_cache` re-imported inside module body (functools also imported by line ~10 if used elsewhere)
**Location:** `hermes_cli/tui/workspace_tracker.py:447`
**Problem:** Late import is style-noise; `functools` not at top of file (verified — only stdlib imports at L13-19). Either move to top or inline `@functools.lru_cache`.
**Fix:** Move to top of file imports.

### L-SK-6 — `types/skill_candidate.py` is a 4-line back-compat shim; only one test references it. Worth retiring with grep+replace.
**Location:** `hermes_cli/tui/types/skill_candidate.py:1-5`
**Problem:** Single test (`test_skill_namespace_phase1.py:237`) imports via shim. Modern path: `from hermes_cli.tui.types import SkillCandidate`. Shim adds no value.
**Fix:** Update the one test, delete shim file.

### L-SK-7 — `_browse_types.py` is also a 5-line back-compat shim; three tests reference it. Same retirement candidate.
**Location:** `hermes_cli/tui/_browse_types.py:1-5`
**Problem:** Comment says "Retire when: 2026-06-01" — that's ~2 weeks out. Three tests reference (`test_nested_browse_overlay.py`, `test_browse_minimap_render.py`). Plan: schedule retirement post-2026-06-01.
**Fix:** Track the retirement date in a memory entry; no code change yet.

### L-SK-8 — `commands.py:240-249` "Unknown command" path — `resolve_command` may raise; broad `except Exception` swallows
**Location:** `hermes_cli/tui/services/commands.py:241-246`
**Problem:** `from hermes_cli.commands import resolve_command as _resolve_command` is late-imported inside except guard. If `_resolve_command` itself raises beyond ImportError (rare), `in_registry=False` flashes "Unknown command" — masks a real bug.
**Fix:** Narrow to `ImportError` only; let other exceptions propagate.

### L-SK-9 — `desktop_notify.py:42-44` module-level `_last_fired` dict is process-global; in long-lived TUI it acts as a per-process notification cache (intended) but across multiple `HermesApp` instances in tests state bleeds
**Location:** `hermes_cli/tui/desktop_notify.py:43`
**Problem:** Tests that instantiate two apps in one process share the dedup window. Edge case; affects test isolation more than production.
**Fix:** Add `_reset_for_testing()` helper that clears `_last_fired`.

---

## Summary

- 4 HIGH:
  - H-SK-1: `start_workspace_tracker` worker missing outer try/except logger.
  - H-SK-2: `ThemeService` has no `teardown()`; deferred refresh + uncancelled timers.
  - H-SK-3: `WorkspaceTracker._session_meta` grows unbounded.
  - H-SK-4: Dead `$spinner-shimmer-dim` TCSS declaration shadows canonical token.
- 11 MED: session-switch hook stall, revert-timer race comment, MotionService reduced-motion thread guard, animation-consumer double-registration, hot-reload watcher path race (acceptable, doc fix), skin-consumer failure pruning, lifecycle Registration name compare order, PromptToolkit clipboard executor lifecycle docs, `services/__init__.py` missing exports, on_compact silent except over-broad, paste race.
- 9 LOW: dead `auto`/`StrEnum` fallback in plan_types, RuntimeError differentiation, cross-service spinner_idx write, dead `rev-search-accent` TODO, late lru_cache import, skill_candidate shim retirement, _browse_types shim retirement, commands `resolve_command` broad except, desktop_notify global dedup dict.

Cross-cutting themes:
- **Worker-thread try/except discipline**: `WatchersService.start_workspace_tracker` lacks the outer crash logger that `_run_git_poll_body` and SessionsService workers all have.
- **Service teardown gaps**: `ThemeService` has no teardown; `MotionService.set_reduced_motion` no thread guard; `CommandsService._revert_timers` race is benign but undocumented.
- **Unbounded state**: `WorkspaceTracker._session_meta`, `desktop_notify._last_fired` (capped at 64 — OK), module-level `theme._skin_consumers` (pruned).
- **TCSS hygiene**: One dead duplicate declaration; one TODO without a token.
- **Shim retirement**: Two back-compat shims (skill_candidate, _browse_types) only kept alive by tests.
- **Service registry exports**: `services/__init__.py` is incomplete vs. registered names.
