# Hermes TUI — Deep Audit Report
**Date:** 2026-05-17  
**Method:** 7 parallel Opus subagents, one per subsystem domain  
**Scope:** All 199 Python files under `hermes_cli/tui/`  
**Status:** DRAFT — pending spec assignment

---

## Summary

| Domain | HIGH | MED | LOW | Total |
|---|---|---|---|---|
| Core App & Services | 12 | 27 | 22 | 61 |
| Streaming & Response Flow | 10 | 17 | 15 | 42 |
| Tool Block Subsystem | 11 | 14 | 16 | 41 |
| Input & Composer | 10 | 16 | 11 | 37 |
| Widgets & Overlays | 12 | 12 | 18 | 42 |
| Skin / Theme / Config | 7 | 10 | 9 | 26 |
| Animation & Braille | 5 | 9 | 10 | 24 |
| **TOTALS** | **67** | **105** | **101** | **273** |

---

## Cross-Cutting Themes

Five patterns account for the majority of HIGH and MED issues:

1. **Exception discipline violations** — `except Exception: pass` without `_log.exception`/`exc_info=True` is pervasive across all 7 domains. Per project CLAUDE.md, every except block must log with exc_info, re-raise, or have an explicit justification comment with a valid IL-8 keyword. Many blocks have "intentional_fire_and_forget" or vague comments that do not match the IL-8 vocabulary.

2. **Thread-safety gaps** — Several counter increments and reactive reads happen from worker threads without marshalling. The `io.py` `_io_dropped_chunks_this_turn` counter is written from both worker and event-loop threads with no synchronization. SDF morph has a module-level mutable canvas shared across instances.

3. **Lifecycle/memory leaks** — Timer and worker cleanup on unmount is inconsistent. `TTEWidget` has no `on_unmount`. `CharacterPacer` schedules timers against `app` rather than the owner widget. `AnimationClock` silently evicts subscribers without notifying them. Some nameplates leak hook registrations on unmount failure.

4. **Streaming pipeline invariant violations** — The ring-check in `commit_paragraph` executes after the EOPD-3 ratchet, violating I-2. `_last_prose_idx` is not reset in `flush()`, enabling cross-turn out-of-bounds rewrites. TGP delete sequences write to `sys.stdout` (Textual-captured) instead of `sys.__stdout__`.

5. **Dead / broken code** — `PaneManager.on_resize()` is called but the method doesn't exist (v2 layout resize is permanently broken). `app._queue_probe` references a non-existent app attribute. `WorkspaceService` is a dead stub with `NotImplementedError` bodies still registered in `TEARDOWN_ORDER`.

---

## Domain 1: Core App & Services

### HIGH

**H-CA-1** `app.py:1136` — `self._pane_manager.on_resize(w, h)` calls a non-existent method. `PaneManager` defines `update_for_size`, never `on_resize`. V2 layout resize is permanently broken.

**H-CA-2** `services/io.py:221` — `app._queue_probe.record_drop()` always raises `AttributeError`. `_queue_probe` is a module-level singleton in `perf`, not an app attribute. Drop-count on the head-drop fallback path is permanently dead.

**H-CA-3** `services/io.py:175-193` — `write_output` is called from worker threads. It reads Textual reactives (`app.status_output_dropped`) off-loop (racy stale reads) and increments `app._io_dropped_chunks_this_turn` from the worker thread without synchronization.

**H-CA-4** `services/io.py:224` — Same `_io_dropped_chunks_this_turn` counter written from both worker and event-loop threads (unsynchronized int mutation).

**H-CA-5** `session_manager.py:73` — `SessionIndex.read()` inside `add_session`/`remove_session`/`update_active` under lock does not atomically lock the JSON file. Two worktree processes can race-overwrite each other's `sessions.json` edits (last-writer-wins silently drops edits).

**H-CA-6** `session_manager.py:130-145` — `teardown()` reads+nulls `_pending_write_timer` outside the lock; concurrent `write()` can create a second timer between teardown's read and its null assignment.

**H-CA-7** `services/sessions.py:217` — `index.update_active(session_id)` queues a 0.2 s debounced write, but `app.exit()` triggers `execvp` immediately. The timer never fires; `active_session_id` is never persisted on session switch.

**H-CA-8** `services/sessions.py:236-239` — `session_id` passed to `execvp` is not validated. A malicious `sessions.json` entry could inject shell-unsafe characters (low severity in practice but unvalidated path).

**H-CA-9** `services/watchers.py:354-360` — `getattr(self.app, "config", {})` always returns `{}`. `HermesApp` has no `.config`; the real config lives at `self.app.cli._cfg`. Compact threshold config is permanently ignored.

**H-CA-10** `services/commands.py:206` — `/clear` worker has no `_unmounting` guard; post-exit `handle_clear_tui()` will query destroyed DOM.

**H-CA-11** `services/lifecycle_hooks.py:138` — `fire()` is not asserting main-thread; a theoretical off-loop call tears down services via hooks from a worker thread.

**H-CA-12** `services/sessions.py:101` — `set_interval` timer handle stored in two places (`app._sessions_poll_timer` + local). `switch_to_session` stops it but does not null `app._sessions_poll_timer`, so `on_unmount` re-stops a stopped timer.

### MED (selected — full list in appendix)

**M-CA-1** `app.py:215-239` — `_HermesScreen._forward_event` bare `except` with no log.  
**M-CA-2** `app.py:1062` — Pane layout restore swallows all exceptions silently.  
**M-CA-3** `services/io.py:130` — Per-chunk record_raw failure logs at warning but leaves stream state diverged.  
**M-CA-4** `services/sessions.py:166` — `poll_session_index` swallows all exceptions; persistent JSON failures silently freeze session bar.  
**M-CA-5** `services/watchers.py:317-330` — `on_compact` swallows three DOM operations with bare pass.  
**M-CA-6** `services/workspace.py` — `WorkspaceService` is a dead stub (all methods raise `NotImplementedError`) still registered in `TEARDOWN_ORDER`.  
**M-CA-7** `session_manager.py:259` — `save_layout_blob` swallows `OSError` silently.  
**M-CA-8** `io_boundary.py:54` — `_live_child_pids` is a module-level set; leaks between test App instances.  
**M-CA-9** `services/keys.py:701` — `_reset_turn_state` failures logged at debug; stale plan/budget state persists into next turn.  
**M-CA-10** `services/browse.py:36` — `mount_minimap_default` sync alias bypasses async path; should be `@deprecated`.

### LOW (22 items — full list in appendix)

---

## Domain 2: Streaming & Response Flow

### HIGH

**H-ST-1** `response_flow.py:988` — Ring check in `commit_paragraph` executes **after** the EOPD-3 ratchet block. A prefix-extended paragraph already in the ring bypasses I-2 deduplication and gets silently re-emitted.

**H-ST-2** `response_flow.py:1083-1085` — ISPD-2 exact-equal-adjacent check is duplicated in `_commit_to_log` and `_commit_to_log_inline` wrappers but missing in `_do_commit`. I-1 mandates `commit_paragraph` as the sole chokepoint; wrapper-level dedup breaks the contract.

**H-ST-3** `response_flow.py:1110-1161` — `_commit_to_log_inline` does not apply the EOPD-3 prefix-extension ratchet. Image-bearing lines with prefix extensions create a new log entry on every chunk.

**H-ST-4** `response_flow.py:1184-1188` — `deque.remove()` is O(n) on the hot streaming path AND breaks the FIFO invariant claimed in the concept doc: removing an interior item before appending the new one changes eviction order.

**H-ST-5** `response_flow.py:1221` — `assert` enforcing ring overflow invariant is stripped by `python -O` in production.

**H-ST-6** `response_flow.py:2007-2032` — `_write_prose_inline_emojis` calls `_apply_write_to_log` directly, bypassing the ring check. FM-3 cross-gap dups of emoji-decorated lines are not caught.

**H-ST-7** `response_flow.py:2107-2199` — `flush()` does not reset `_last_prose_idx = None`. Cross-turn EOPD-3 rewrites can target a stale index from the prior turn.

**H-ST-8** `inline_prose.py:303-306` — TGP image-delete sequences write to `sys.stdout` (Textual-captured) instead of `sys.__stdout__`. Eviction deletes are swallowed; allocated Kitty image IDs leak until app exit.

**H-ST-9** `body_renderers/search.py:434` — `_update_footer` swallows all exceptions with bare `except Exception: pass`. Programming errors (e.g. renamed `_SearchFooter`) become permanently silent.

**H-ST-10** `body_renderers/_grammar.py:177` — `SkinColors.from_app` swallows `get_css_variables` exceptions with debug-only log; caller gets un-skinned renderer for rest of turn with no signal.

### MED (17 items)

**M-ST-1** `response_flow.py:837` — `_injecting_section_blank` not reset in `flush()`.  
**M-ST-2** `response_flow.py:2316` — Math render double-fallback failure drops block silently; no user-visible "(math render failed)" placeholder.  
**M-ST-3** `response_flow.py:1404` — 65 KiB overflow truncates head; no state reset to NORMAL; truncated fenced block corrupts subsequent parsing.  
**M-ST-4** `body_renderers/streaming.py:606` — `extract_sidecar` swallows at debug; Enter-to-open failures are invisible in production.  
**M-ST-5** `body_renderers/json.py:124` — `MemoryError` caught alongside `JSONDecodeError`; OOM masquerades as parse error.  
**M-ST-6** `body_renderers/__init__.py:165` — `SkillRenderer` in `_STREAMING_TIER_RENDERERS` is never matched by the probe table; skill tool streaming degrades from O(1) to O(n) lookup.  
**M-ST-7** `response_flow.py:2293` — Math worker doesn't check `_detached` before `safe_call_from_thread`; may write into torn-down log.  
**M-ST-8** `body_renderers/browser_snapshot.py:125` — `build()` logs then re-raises; double-logging or silent swallow depending on caller.  
**M-ST-9** `streaming_microcopy.py:323` — Unhandled category fallback returns `Text()` (empty); stall indicator disappears for unknown categories.  
**M-ST-10** `partial_json.py:78` — 4 GiB seek-state streams can cause O(n²) re-seek; no runtime guard.

### LOW (15 items — appendix)

---

## Domain 3: Tool Block Subsystem

### HIGH

**H-TB-1** `services/tools.py:1124` — `append_tool_output` transitions STARTED→STREAMING but doesn't gate on the current phase. Lines arriving in GENERATED, PENDING, or COMPLETING are silently appended without a valid PHASE transition.

**H-TB-2** `services/plan_sync.py:50-68` — `PlanSyncBroker.on_view_state` has a wildcard `case _: raise AssertionError(...)`. An unknown PHASE value crashes the event loop. Should use `assert_exhaustive(new)` (static checker, not runtime bomb).

**H-TB-3** `tool_blocks/_streaming.py:1014` — REMOVED state arms a 600ms `_settled_timer` same as DONE/ERROR. If the block is unmounted before the timer fires, the callback accesses detached DOM. No `is_mounted` guard.

**H-TB-4** `services/tools.py:1271` — `start_tool_call` preemption flash nested try/except: inner `except Exception: pass` swallows all non-KeyError flash failures. Both channel and fallback failures leave the user with no feedback signal.

**H-TB-5** `tool_panel/_footer.py:619` — `_render_footer` recomputes `_is_streaming` from raw block flags rather than using the axis-bus value `self._is_streaming`. Local recomputation can diverge from the PHASE axis.

**H-TB-6** `tool_blocks/_streaming.py:856` — Scroll-state probe wraps ToolTail update in `except Exception: pass`. When OutputPanel isn't mounted yet, the badge never appears.

**H-TB-7** `tool_blocks/_streaming.py:485` — `on_unmount` stops `_remove_adopted_timer` without nulling it; second stop attempt (if `complete()` also stopped it) may throw in some Textual versions.

**H-TB-8** `tool_blocks/_streaming.py:401` — `append_line` posts `StreamingLineAppended` without checking `_abandoned`. Post-abandon chunks cause a message storm against a detached parent group.

**H-TB-9** `tool_panel/_completion.py:556` — `KeyError` on adoption desync logged at DEBUG. The comment admits "this is a known desync bug" but hides it from production logs.

**H-TB-10** `tool_blocks/_streaming.py:764` — At DEAD stall, render timer stops but `_pending` unflushed lines are not explicitly flushed before timer restart on late-chunk path.

**H-TB-11** `services/tools.py:202` — `set_axis()` reads old value before the `_in_set_axis` guard; concurrent off-loop writes can race the dedup check.

### MED (14 items)

**M-TB-1** `services/tools.py:1443` — `error_category` axis only set when `raw_tail` is non-empty; empty-stderr error completions never get remediation hint.  
**M-TB-2** `tool_blocks/_streaming.py:737` — `StallLevelChanged` posted without `is_attached` guard.  
**M-TB-3** `tool_panel/_completion.py:198` — `_update_kind_from_classifier` swallows all exceptions at debug; classifier bugs are invisible.  
**M-TB-4** `tool_panel/_completion.py:298` — `_swap_renderer` double-fallback leaves body in inconsistent state.  
**M-TB-5** `tool_group.py:881` — `_streaming_err_count` subtraction can go negative-then-clamped; group header error count becomes inaccurate.  
**M-TB-6** `tool_panel/_core.py:578` — ERR phase class write swallows any exception; stale layout-class bugs masked.  
**M-TB-7** `tool_panel/layout_resolver.py:447` — STREAMING phase blocks ALL user overrides; concept doc says user override should beat width gate.  
**M-TB-8** `tool_blocks/_header.py:223` — `_on_axis_change` doesn't handle "kind" axis; header doesn't refresh after classifier result.  
**M-TB-9** `tool_blocks/_streaming.py:336` — History-cap eviction doesn't update `_truncated_line_count`; header shows line count higher than copyable content.  
**M-TB-10** `services/feedback.py:419` — Channel pruning is O(N) per flash; unbounded cost for large sessions.

### LOW (16 items — appendix)

---

## Domain 4: Input & Composer

### HIGH

**H-IN-1** `_composer_shared.py:34` — `_stash_draft_before_inject` swallows all exceptions at debug level. Silent loss of user's in-progress draft text on stash failure.

**H-IN-2** `_composer_shared.py:45` — `_restore_draft_after_dismiss` clears `_draft_before_inject = None` unconditionally (outside the try success path). Restore failure silently destroys the stash; no retry possible.

**H-IN-3** `input/widget.py:694` — Drop-detection `except Exception` falls through to text-submit with only debug log. User intended a file drop but gets raw path text submitted.

**H-IN-4** `input/widget.py:860` — `_on_paste` drag-paste resolution exception swallowed with no log. "Drop didn't work" is invisible to operators.

**H-IN-5** `input/_history.py:111` — `_load_history` `except OSError: pass` silently empties history on disk errors with no log and no backup.

**H-IN-6** `input/_history.py:165` — History rollback on write failure catches `IndexError`/`ValueError` silently; in-memory history can be left corrupt.

**H-IN-7** `input/widget.py:470-560` — `_resolve_assist` PICKER rollback re-enters `_resolve_assist(NONE)` recursively; the dual teardown of `_hide_completion_overlay()` + `_path_overlay_pending` reset runs twice in the failure path.

**H-IN-8** `input/_path_completion.py:143` — `_cached_wd` / `_cached_wd_key` are class-level attributes (effectively never invalidated when cursor moves to a different KIND).

**H-IN-9** `input/_history.py:177` — On `run_worker` failure, `_write_fn()` is called synchronously on the event loop (disk I/O blocks). DA-F criterion 3 violated.

**H-IN-10** `input/widget.py:710` — Enter-with-overlay swallows completion `action_accept_autocomplete` exception and falls through to text submit with no log; `/cmd` text submits as chat message.

### MED (16 items)

**M-IN-1** `input/widget.py:438` — `_set_input_locked(False)` doesn't reset stale `_pre_lock_disabled` from init-time capture.  
**M-IN-2** `input/_history.py:264` — `duration=9999` magic number used 4× for persistent hints; no constant.  
**M-IN-3** `input/_history.py:529` — Rev-search re-find on every keystroke without debouncing; O(n) scan on large histories stalls typing.  
**M-IN-4** `input/widget.py:879` — `on_text_area_changed` re-enters via sanitised `load_text`; history/stash invalidation runs on unsanitised text first, then skipped on second entry.  
**M-IN-5** `completion_list.py:179` — `_refresh_fuzzy_color` may leave mixed partial skin state after mid-method exception.  
**M-IN-6** `completion_list.py:420` — `watch_highlighted` exception swallowed at debug; SlashDescPanel preview desync silently.  
**M-IN-7** `input/widget.py:1227` — `action_undo` broad except masks real bugs; may revert with desynced `attached_images`.  
**M-IN-8** `path_search.py:217` — Directory scan swallows all OSErrors; no warning when failure rate is high.  
**M-IN-9** `input/widget.py:1097` — `on_completion_overlay__auto_dismiss_bubble` probe failure falls through to `_resolve_assist(NONE)` even when a modal is present; defeats the focus-discipline guard.

### LOW (11 items — appendix)

---

## Domain 5: Widgets & Overlays

### HIGH

**H-WO-1** `widgets/thinking.py:43` — `_schedule_awaitable` swallows all exceptions from `asyncio.ensure_future`; mount failure leaves widget half-constructed.

**H-WO-2** `widgets/output_panel.py:469` — `evict_old_turns` swallows all exceptions on `child.remove()`; stale `MessagePanel`s accumulate in DOM.

**H-WO-3** `widgets/inline_media.py:444` — `AttachmentBar._highlight_existing` and `_sync_oldness_chip` called from base class but defined only on `InlineImageBar` subclass; instantiating bare `AttachmentBar` with `direction="inbound"` crashes with `AttributeError`.

**H-WO-4** `widgets/prose.py:444` — Worker dispatch exception swallowed silently for PIL image rendering; images never appear with no log.

**H-WO-5** `widgets/nameplate.py:206` — `watch()` registration failure swallowed with `except Exception: pass`; nameplate freezes at initial phase state.

**H-WO-6** `widgets/nameplate.py:213` — `hooks.register` failures swallowed; nameplate will not show error styling if registration fails.

**H-WO-7** `widgets/nameplate.py:234` — `hooks.unregister_owner` failure in `on_unmount` swallowed; `on_error_set`/`on_error_clear` hooks leak, calling methods on detached widget.

**H-WO-8** `widgets/output_panel.py:469` — `evict_old_turns` does not call `_response_engine.teardown()` before eviction; streaming engines hold strong refs to live widgets during eviction.

**H-WO-9** `widgets/message_panel.py:418` — `OutputPanel` badge increment wrapped in `except Exception: pass`; only `NoMatches` is expected but all exceptions are swallowed.

**H-WO-10** `widgets/thinking.py:519` — `on_unmount` nulls `_anim_surface`/`_label_line` **before** calling `super().on_unmount()`; `ManagedTimerMixin` callbacks that reference these fields crash during shutdown.

**H-WO-11** `widgets/inline_media.py:218` — TGP delete-sequence cleanup swallows exceptions without `exc_info=True`; Kitty image-leak diagnosis is impossible.

**H-WO-12** `widgets/code_blocks.py:340` — Browse-anchored CSS timer swallowed silently; `--browse-newly-anchored` class stays permanently if timer fails.

### MED (12 items)

**M-WO-1** `overlays/_modal_mixin.py:194` — `dismiss_overlay` swallows `RuntimeError` without `exc_info=True`; unexpected Textual errors untraceable.  
**M-WO-2** `overlays/interrupt.py:212` — Two duplicate Escape bindings; second is unreachable dead code.  
**M-WO-3** `widgets/output_panel.py:469` — No `MessagePanel.on_unmount` to tear down `_response_engine` on eviction.  
**M-WO-4** `widgets/plan_panel.py:131` — Escape doesn't `event.stop()` on focus-restore failure; propagates to modal layer, may dismiss overlay unintentionally.  
**M-WO-5** `widgets/thinking.py:1001` — Thread-safety assert inside `_tick` uses `assert` (stripped by `python -O`); safety net gone in production.  
**M-WO-6** `widgets/overlays.py:894` — `_scroll_to_match` timer holds strong ref to panel; if panel evicted before 0.5 s, GC is delayed.  
**M-WO-7** `widgets/renderers.py:485` — `CopyableBlock.on_click` clipboard exception swallowed silently; user press copy → nothing happens, no feedback.  
**M-WO-8** `widgets/inline_media.py:471` — `InlineThumbnail.ThumbnailClicked` may not bubble correctly when mounted outside `InlineImageBar`.  
**M-WO-9** `widgets/message_panel.py:374` — `on_mount` has no `super().on_mount()` call; documented as `il-super-chain-1-exempt` but asymmetric with `on_unmount`.  
**M-WO-10** `widgets/overlays.py:632` — `dismiss_overlay` cancels debounce timer but no try/except around `.stop()`; stale handle stays on exception, future open-search won't reschedule.

### LOW (18 items — appendix)

---

## Domain 6: Skin / Theme / Config

### HIGH

**H-SK-1** `services/theme.py:99` — `refresh_skin_consumers` swallows per-callback `Exception` without consumer identity in log; broken consumer is invisible and wedged permanently.

**H-SK-2** `theme_manager.py:597` — `load()` groups `OSError` with `SkinError`/`SkinValidationError`; a genuine I/O error (permission denied, ENOSPC) is silently treated as a recoverable skin error.

**H-SK-3** `theme_manager.py:768` — `apply()` swallows `refresh_css()` failure; consumer walk runs against the OLD CSS state. Torn skin state with no signal to caller.

**H-SK-4** `theme_manager.py:130` — `is_runtime_css_var` filters `tool-glyph-*` but no producer in the codebase writes those keys. Either dead filter or missing producer code path.

**H-SK-5** `theme_manager.py:866` — `check_for_changes` calls `refresh_skin_consumers()` explicitly after calling `apply()`, which already calls it internally (SKN5-16 fix). Double-walk on every hot-reload.

**H-SK-6** `theme_manager.py:866` — `check_for_changes` may be invoked off-loop (via watcher thread path); `refresh_skin_consumers()` called from a worker thread is unsafe — consumers touch Textual widgets.

**H-SK-7** `theme_manager.py:583` — `load()` control flow has nested `raise` inside `except SkinValidationError` blocks that chain back to the outer handler; hard-to-follow and rollback path is accidentally coupled.

### MED (10 items)

**M-SK-1** `theme_manager.py:340` — `primary-darken-3` declared in Python only; likely fails drift gate unless explicitly exempted.  
**M-SK-2** `theme_manager.py:380` — `shimmer-dim` / `spinner-shimmer-dim` deprecation is one-way only; no aliasing at validation time.  
**M-SK-3** `services/spinner.py:93` — Inline hex fallbacks duplicate `COMPONENT_VAR_DEFAULTS`; drift hazard.  
**M-SK-4** `theme_manager.py:436` — `user-accent` declared in COMPONENT_VAR_DEFAULTS and TCSS but no consumer found.  
**M-SK-5** `theme_manager.py:679` — Emergency-fallback consumer crash logged at `warning` but should be `error`.  
**M-SK-6** `skin_loader.py:138` — `load_skin()` is dead; `load_skin_full()` does everything. `load_skin` has already drifted (missing collision-warning logic).  
**M-SK-7** `services/theme.py:127` — `ThemeService.__init__` imports `animation._register_animation_skin_consumers` at construction time (before full app mount); circular import risk.  
**M-SK-8** `services/theme.py:482` — Timer `stop()` swallow uses `except Exception: pass`; Timer.stop() doesn't raise in Textual 8.x so the except catches unknown bugs.  
**M-SK-9** `theme_manager.py:907` — `_watch_loop` `RuntimeError` swallowed on exit; hot-reload silently dies with no diagnostic.  
**M-SK-10** `services/theme.py:185` — 7 nearly-identical per-kind refresh loops; should be consolidated into registry pattern.

### LOW (9 items — appendix)

---

## Domain 7: Animation & Braille

### HIGH

**H-AN-1** `widgets/tte_widget.py` — `TTEWidget` has no `on_unmount`; background TTE `@work(thread=True)` worker not cancelled on widget removal. Callers waiting on `_done_event` may deadlock if widget is removed mid-play.

**H-AN-2** `sdf_morph.py:194` — Module-level `_mask_canvas_cache` (`BrailleCanvas`) is a global mutable singleton shared across `SDFMorphEngine` instances. Two SDF instances (splash + overlay) race on `canvas._chars.clear()` + `canvas.set(...)`.

**H-AN-3** `animation.py:386` — `AnimationClock.tick` silently evicts subscribers after 5 failures. The widget holding the handle is never notified; animation freezes with no signal.

**H-AN-4** `character_pacer.py:118` — `_start_timer` schedules against `app.set_interval` (not the owner widget). Owner unmount without explicit `pacer.stop()` leaves a 60Hz orphan timer firing on a dead `_on_reveal` bound method.

**H-AN-5** `sdf_morph.py:111` — `SDFBaker.bake` swallows all exceptions and sets `baker.failed = True` with `_log.warning`. Callers use only the `failed` flag probe; the split error reporting breaks "see log for details" contract.

### MED (9 items)

**M-AN-1** `drawbraille_overlay.py:540` — SDFMorphEngine internal color state not reset on skin swap; engine keeps constructor-baked colors after hot-reload.  
**M-AN-2** `anim_orchestrator.py:95` — `_make_engine` returns partially-mounted engine after `on_mount` failure; subsequent frames bake-fail silently.  
**M-AN-3** `anim_orchestrator.py:476` — `TrailCanvas._w`/`_h` monkey-patched as external attributes; no official resize method. Dimension mismatch always re-allocates.  
**M-AN-4** `_tte_cache.py:59` — Cache key excludes `_frame_rate`; cache hit from `_frame_rate=0` replayed with `_frame_rate=30` yields different frames.  
**M-AN-5** `drawbraille_overlay.py:611` — `on_resize` calls `sdf_morph._noise_grid.cache_clear()` unconditionally on every resize, even for spurious events; visible stutter.  
**M-AN-6** `drawbraille_overlay.py:703` — `_effective_size` swallows `RuntimeError`/`AttributeError` without log.  
**M-AN-7** `tte_runner.py:163` — `color_mod = None` dead assignment; unused variable.  
**M-AN-8** `anim_engines/_base.py:102` — `TrailCanvas.decay_all` rebuild loop is O(n); could be dict comprehension.  
**M-AN-9** `anim_orchestrator.py:95` — Engine `on_mount` failure should fall back to `"dna"` engine, not return partial instance.

### LOW (10 items — appendix)

---

## Appendices

### Appendix A — Complete LOW severity list

**Domain 1 (Core App, 22 items):** Unused `queue` import (app.py:22), unused `dataclasses`/`enum`/`math`/`platform` imports, duplicate `_os_mod`/`_os` aliases, `ResultSummaryV4` imported under TYPE_CHECKING but unreferenced, magic `_TWD_TOKEN_THRESHOLD` constants undocumented, class-level mutable defaults (`_anim_force`, `_compact_manual`) should move to `__init__`, `_browse_badge_widgets` could be `WeakSet`, `OverlayState.response_queue` missing generic param, unused `Optional` in session_manager, `_os_mod` import alias in io.py, double `il-timer-exempt` comment, `_time` alias inconsistency in commands.py, `_log.warning` firing on every `w` press when unfocused (spam), `_phase_before_error` typed as `str` vs Phase enum, `_mount_minimap_default_compat` sync/async inconsistency, `_RIGHT_PANE_HAS_CONTENT` dead toggle in pane_manager, defensive `try` around `pane_manager` focused_pane lookup is unreachable, `load_discoverability_state` broad swallow at debug, `SessionIndex._handle` swallows `OSError`, `ValidationError` from `None`-less re-raise, `KNOWN_SKILLS` could be frozenset rebuild, `io_boundary._live_child_pids` module global.

**Domain 2 (Streaming, 15 items):** `_commit_with_ring` class-body alias breaks monkeypatch, `_mount_media_callback`/`_prose_callback` not reset in flush(), snippet slice `plain[:60]` not codepoint-safe, NEP-3 boundary check doesn't use `_ring_norm` helper, skin refresh doesn't update `_active_block` pygments theme, TGP render PIL `ImportError` logged as TGP failure (misleading), `ValueError`/`TypeError` on int(start_line) swallowed with no log in code.py, timestamp parse swallowed with no aggregated log in log.py, dead `AttributeError` arm in `_is_numeric` in table.py, `_last_emitted_path` only reset in finalize (latent), `_assert_log_invariant` `_logical_index` check gated on trace flag (concept doc drift), empty Text for unknown category in streaming_microcopy, `highlight_python` noqa comment is wrong, il-stream-* exemption comments duplicated 4×, diff.py `action_copy_hunk` tight coupling to `_svc_theme`.

**Domain 3 (Tool Blocks, 16 items):** `_CYCLE_PERMITTED_STATES` global mutation pattern, `_maybe_mount_skeleton` dead branch (unreachable production guard), `_apply_layout` thread check gap, `_is_streaming` check on dead `_streaming` attribute in tool_group, `set_axis` no-op call in action_retry used as "validation", `FooterPane` single-mount guard prevents test remount, `_STALL_MAP` rebuilt on every render, `_get_group_id` magic number `[9:]`, `_completion.py:556` wrong IL-8 keyword, `_streaming.py:248` annotation vs runtime type, `_completion.py:57` copy_content except: pass without log, history list uses `del hist[0]` O(n) (should be deque), `_shared.py:230` wrong IL-8 keyword, `default_resolver()` singleton never invalidated, `_streaming.py:1322` `_completed` not set on `replace_body_widget`, `_streaming.py:1131` defensive double-check.

**Domain 4 (Input, 11 items):** Asymmetric `cursor_pos` grapheme (getter) vs char (setter), duplicate timer-stop blocks in autocomplete, `_cursor_at_end` double line-split computation, multiple debug-only exception blocks in completion_overlay.py, dead `NATURAL` branch in autocomplete, lazy init of `_rev_match_idx` in history, hardcoded ignore-set in path_search, `on_resize` calls `_refresh_placeholder` on every resize event, overlay handler name fragile to class rename, `input/widget.py:610` asymmetric grapheme handling, completion trigger invariant undocumented.

**Domain 5 (Widgets, 18 items):** Dead `_get_key_color` in status_bar (remove after 2026-06-30), unreachable `yield` in ThinkingWidget.compose, duplicate logger in inline_media.py, duplicate `_log`/`_LOG` in nameplate.py, dead `_tooltip_text` on `StreamingCodeBlock`, TODO env-checks in plan_panel.py, `KeymapOverlay > Static` CSS fragility, broad `except` on `self.size.width` in output_panel, AttachmentBar subclass method invariant unenforced, backward-compat re-exports at file end of renderers.py, dead `_finish_fade` in message_panel, `_DEFAULT_ENGINE_POOL`/`_DEFAULT_EFFECT_POOL` sorted at import, `dismiss_overlay` before read in skill_picker, `set_content` not idempotent in pane_container, nameplate "● thinking" glyph not skin-aware, `_update_pills` stale closure race, `dismiss_overlay` undocumented pass in min_size_overlay, `_scroll_to_match` strong ref delay.

**Domain 6 (Skin, 9 items):** `_hue_rotate` dead function in color_utils, `_expand_short_hex` dead (3-char shorthand blocked at validation), `hashlib` imported even when hot-reload disabled, consumers refreshed with 7 manual loops vs registry pattern, branding defaults duplicated in theme.py vs skin engine, `_Probe(App)` instantiates full Textual App at module import time, `_component_vars_lock` RLock vs Lock inconsistency, module-docstring il-glyph-exempt cosmetic noise in skin_loader, banner content rebuilt on every skin refresh even when hidden.

**Domain 7 (Animation, 10 items):** `MandalaBloomEngine._k` unbounded accumulation, `SierpinskiEngine._BURN_IN` runs every frame (should be first-call only), helix engines use raw `math.cos/sin` instead of LUT, trail-decay ternary duplication across 4 engines, `_log_lag` import fallback smell, numpy fallback in `_resize_sdf` produces different output without warning, duplicate `import random` in `_organic.py`, `perf.py` module singletons accumulate across test App instances (no `reset_all()`), mouse drag handlers in drawbraille swallow broad `Exception`, F401 re-exports in anim_engines `__init__`.

---

### Appendix B — Issue-to-Spec Mapping

| Spec | Issues | Focus |
|---|---|---|
| `spec_tdb_a.md` | H-CA-1, H-CA-2, M-CA-6, H-CA-9, M-CA-10 | Critical crashes & dead code |
| `spec_tdb_b.md` | H-CA-3, H-CA-4, H-AN-2, H-AN-4, M-CA-8 | Thread safety fixes |
| `spec_tdb_c.md` | H-CA-7, H-CA-5, H-CA-6 | Session persistence correctness |
| `spec_tdb_d.md` | H-ST-1..H-ST-7 | Streaming pipeline invariants |
| `spec_tdb_e.md` | H-ST-8, H-AN-1, H-AN-3, H-AN-5 | Lifecycle & resource leaks |
| `spec_tdb_f.md` | H-TB-1..H-TB-5 | Tool block PHASE correctness |
| `spec_tdb_g.md` | H-SK-1..H-SK-7 | Skin/theme correctness |
| `spec_tdb_h.md` | H-IN-1..H-IN-6 | Input/Composer exception discipline |
| `spec_tdb_i.md` | H-WO-2..H-WO-12 | Widget lifecycle fixes |
| `spec_tdb_j.md` | All MED (105 items) | Exception discipline sweep (IL-8 pass) |
