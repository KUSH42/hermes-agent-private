# hermes-agent TUI — Deep Audit Report
**Date:** 2026-05-18  
**Branch:** `feat/textual-migration`  
**Auditors:** 6 parallel Opus subagents (Core App, Streaming, Input/Overlays, Tool Blocks, Skin/Anim, Hygiene)  
**Invariant baseline:** 236 gates — all GREEN at audit start  

---

## Executive Summary

**121 issues found across 6 domains: 23 HIGH · 51 MEDIUM · 47 LOW**

The most actionable findings:

| Domain | H | M | L | Most critical |
|--------|---|---|---|---------------|
| Core App + Services | 5 | 12 | 10 | Streaming sentinel gap loses `on_streaming_start` on aborted turns (H-AS-5) |
| Streaming + Rendering | 4 | 6 | 6 | Inline ImageSpans silently dropped by EOPD-3 ratchet (H-SR-1); reflow races chokepoint mid-stream (H-SR-4) |
| Input + Composer + Overlays | 4 | 10 | 9 | Paste lock never released on subprocess error (H-IC-1); picker.dismiss() AttributeError (H-IC-4) |
| Tool Block Subsystem | 4 | 7 | 6 | `set_block_state` never called from production (H-TB-1); preemption flash fires after channel GC'd (H-TB-3) |
| Skin + Theme + Animation | 3 | 8 | 9 | `WeakMethod is` vs `==` bug leaks consumer registry (H-STA-1/2) |
| Test Coverage + Hygiene | 3 | 8 | 7 | `_legacy.py:635` lint comment inside string literal, 33 DeprecationWarnings/run (H-HY-1) |

**Specs drafted:** AUD-A through AUD-F cover all HIGH issues + highest-impact MEDIUMs.

---

## Section 1: Core App + Services

### HIGH issues

#### H-AS-1: `handle_clear_tui` guard stuck on scheduling failure
**File:** `hermes_cli/tui/services/commands.py:205-206`  
**Problem:** `_clear_animation_in_progress = True` is set before `run_worker(...)`. If `run_worker` fails to schedule, the flag stays True permanently, blocking all subsequent `/clear` invocations. Also: exceptions in the coroutine body before `finally` (e.g. `NoMatches` on lazy `query(MessagePanel)`) leave the guard set.  
**Fix:** Wrap the `run_worker` call in `try/except` that resets `_clear_animation_in_progress = False`; ensure the `finally` in `handle_clear_tui` fires on every exit path.

#### H-AS-2: `switch_to_session` silently drops active_session_id on `_rmw` failure
**File:** `hermes_cli/tui/services/sessions.py:215-242`  
**Problem:** `_rmw(_set_active, sync=True)` is called inside `try/except (RuntimeError, AttributeError, OSError)`. On failure it logs at DEBUG only, then fires `exit()` anyway — spawning the new process without updating `sessions.json`. The user's intended switch is silently dropped; active_session_id in the index still points to the old session.  
**Fix:** On `_rmw` failure: call `_flash_hint("Session switch failed — see log", 3.0, level=_FLASH_ERROR)` and `return` before firing any `on_session_switch` or `exit()`.

#### H-AS-3: `_pending_exec` runs after FeedbackService teardown — no recovery surface
**File:** `hermes_cli/tui/app.py:1237-1244`  
**Problem:** `on_unmount` calls `_pending_exec()` AFTER `shutdown_services()`. If `execvp` raises (binary not found), `_log.exception` runs but there is no fallback — the process lingers in half-torn-down state with no UI.  
**Fix:** Move `_pending_exec` before `shutdown_services()` so feedback is still alive; OR add `sys.exit(1)` after the logged exception.

#### H-AS-4: `lc_clear_streaming_blocks` and related lifecycle hooks catch bare `Exception` at DEBUG
**File:** `hermes_cli/tui/services/lifecycle_hooks.py:254-259` (and ~5 other hooks in the same file)  
**Problem:** Real bugs (e.g. wrong type on `_last_file_tool_block` setter) are swallowed silently at DEBUG level. Production logs show nothing; the hook appears to have succeeded.  
**Fix:** Narrow each catch to the specific expected type (e.g. `NoMatches`, `AttributeError`). Log unexpected `Exception` at `warning(..., exc_info=True)`.

#### H-AS-5: Aborted turn skips `None` sentinel — `_first_chunk_in_turn` stays False
**File:** `hermes_cli/tui/services/io.py:67-91`; `hermes_cli/tui/app.py` (`watch_agent_running`)  
**Problem:** When a turn aborts via `agent_running → False` without the agent sending a `None` sentinel (exception in agent thread before `flush_output`), the consumer remains stuck. `_first_chunk_in_turn` stays `False`, so the next turn's first chunk is mis-classified as a continuation — `on_streaming_start` never fires, breaking spinner and header state.  
**Fix:** In `watch_agent_running(False)`, call `app._svc_io.flush_output()` (or enqueue a reset token) so the consumer resets `_first_chunk_in_turn = True` and fires `on_streaming_end` exactly once.

---

### MEDIUM issues

#### M-AS-1: `create_new_session` worker leaks `proc` on exception
**File:** `hermes_cli/tui/services/sessions.py:291-327`  
**Problem:** Between `subprocess.Popen(...)` and `poll_state_until_pid(...)`, if the `@work` body raises, `proc` is never terminated.  
**Fix:** Add `except Exception: proc.terminate(); raise` around the post-Popen block.

#### M-AS-2: `push_modal`/`pop_modal` have no thread-guard assertion
**File:** `hermes_cli/tui/app.py:675-722`  
**Problem:** Documented as event-loop-only, but no assertion enforces it. Concurrent dismiss calls can corrupt the modal stack list.  
**Fix:** Add `assert threading.current_thread() is threading.main_thread()` at entry of both methods.

#### M-AS-3: Spinner cache holds detached widget refs after DOM layout swap
**File:** `hermes_cli/tui/services/spinner.py:64-71`  
**Problem:** `_cached_input_area` checked via `is_mounted` but can reference a stale widget if the layout is rebuilt with a new widget at the same `#id`.  
**Fix:** Also compare widget identity hash; invalidate cache in layout-swap paths.

#### M-AS-4: `BashService.kill` — `ProcessLookupError` between SIGTERM and SIGKILL leaves `_running = True`
**File:** `hermes_cli/tui/services/bash_service.py:70-93`  
**Fix:** Add `except ProcessLookupError: self._running = False; return` inside the escalation block.

#### M-AS-5: `ClipboardService._spawn` leaks threads — not routed through `_executor`
**File:** `hermes_cli/tui/services/clipboard.py:101-138`  
**Fix:** Route clipboard I/O through `_executor.submit` or cap raw Thread count.

#### M-AS-6: `SessionIndex._rmw` does sync I/O on the event loop
**File:** `hermes_cli/tui/session_manager.py:191-208`  
**Fix:** Offload `switch_to_session`'s `_rmw` to a worker, or remove the misleading "<1ms" comment and acknowledge the latency budget.

#### M-AS-7: `AgentLifecycleHooks.fire` is O(n²) on dead WeakMethod prune
**File:** `hermes_cli/tui/services/lifecycle_hooks.py:144-156`  
**Fix:** Collect dead entries in a set during iteration; prune once after the loop.

#### M-AS-8: `_on_streaming_end` registered twice — for `on_streaming_end` AND `on_turn_end_any`
**File:** `hermes_cli/tui/app.py:1771-1773`  
**Fix:** Remove the safety `on_turn_end_any` registration; rely on the explicit end-of-turn sentinel.

#### M-AS-9: `IOService.consume_output` yields on every chunk — stalls under burst
**File:** `hermes_cli/tui/services/io.py:150`  
**Fix:** Yield every N=4 chunks instead of every chunk.

#### M-AS-10: *(see H-AS-3)* — same root cause.

#### M-AS-11: `init_sessions` session bar stale after `NoMatches`
**File:** `hermes_cli/tui/services/sessions.py:66-78`  
**Fix:** Schedule `refresh_session_bar` via `call_after_refresh` when the bar isn't yet mounted.

#### M-AS-12: `_revert_engine` can call `drawbraille_show_hide` on torn-down spinner
**File:** `hermes_cli/tui/services/commands.py:779-793`  
**Fix:** Add `if self._svc_spinner is None: return` guard; `_unmounting` alone isn't sufficient if teardown order changes.

---

### LOW issues

**L-AS-1** `pane_manager.apply_center_split:243` — bare `except Exception` should be `except NoMatches`  
**L-AS-2** `app.py:1257-1264` — startup crash should also flash hint to user  
**L-AS-3** `session_manager.py:404-406` — `stop()` join timeout may slow teardown by 1s; document  
**L-AS-4** `app.py:2363` — `_value` watcher param should be `value`  
**L-AS-5** `app.py:1160` — `first(MinSizeBackdrop)` could raise; low risk  
**L-AS-6** `services/keys.py:118` — reads `inp._mode` private attr across module boundary  
**L-AS-7** `bash_service.py:140-144` — stdout read loop has no timeout; document assumption  
**L-AS-8** `services/io.py:204-231` — `flush_output` up to 50ms on event loop; document  
**L-AS-9** `app.py:724-747` — triple-nested except on dismiss; refactor to helper  
**L-AS-10** `app.py:1116` — event reference retained after `_pending_resize = None`; benign

---

## Section 2: Streaming + Rendering Pipeline

### HIGH issues

#### H-SR-1: EOPD-3 ratchet drops ImageSpans on prefix-extension (inline kind)
**File:** `hermes_cli/tui/response_flow.py:1007-1027`  
**Problem:** `commit_paragraph` runs EOPD-3 for `kind in ("prose","inline")`. When the inline branch detects a prefix-extension match, it calls `_apply_write_to_log(idx, rich_text)` with plain `rich_text` — the `write_fn` carrying ImageSpans is dropped. The caller has no retry path; spans are silently lost.  
**Fix:** Skip the EOPD-3 ratchet when `kind == "inline"` AND `write_fn is not None`. Inline prefix-extension dedup belongs in `write_inline` (Sub-fix C) which handles it without losing spans.

#### H-SR-2: `_apply_write_to_log` tail-replay destroys ImageSpans on all prior inline lines
**File:** `hermes_cli/tui/response_flow.py:1262-1274`  
**Problem:** The 32-entry tail-window rewrite calls `_prose_log.clear()` then replays `_log_texts[tail_start:]` via `write_with_source`. `_log_texts[i]` stores plain Rich Text; the ImageSpan list lives only in `InlineProseLog._inline_lines[i]`, which `clear()` wipes. Every prior inline-image line in the last 32 entries becomes plain text.  
**Fix:** (a) Walk only the target index and call `_replay_inline_op` for inline indices (parallel `_inline_log_lines` dict), or (b) gate the tail-window replay on "no inline lines present" and fall through to a single-entry in-place patch otherwise.

#### H-SR-3: Inline-kind commits bypass `_dup_body_ring` — violates concept I-2
**File:** `hermes_cli/tui/response_flow.py:999-1003, 1041-1042`  
**Problem:** Ring lookup and ring-add are both gated `if kind == "prose"`. Inline emissions never participate in the engine ring. Concept I-2 explicitly includes `KIND ∈ {PROSE, INLINE}`. Duplicate inline lines ≥2 paragraphs apart with different trailing glyphs slip through both Sub-fix B (plain equality, no `_ring_norm`) and Sub-fix C (immediate prefix only).  
**Fix:** Drop the `kind == "prose"` gate on ring lookup and ring-add. Add a STR2-2 carve-out for in-place rewrites only, not ring participation.

#### H-SR-4: Response prose log never calls `set_streaming(True)` — reflow races chokepoint mid-stream
**File:** `hermes_cli/tui/widgets/renderers.py:380-405`; `widgets/message_panel.py`  
**Problem:** `CopyableRichLog._streaming_active` defers reflow while streaming. But the main response prose log never has `set_streaming(True)` called when a turn begins. If the user resizes mid-turn, `on_resize` schedules `_do_reflow` — the guard sees `_streaming_active=False` and reflow races `_apply_write_to_log`. This is exactly the FM-5 "reflow ghost replay" pathway.  
**Fix:** Call `prose_log.set_streaming(True)` in `MessagePanel.new_response_section`; call `prose_log.set_streaming(False)` in `MessagePanel.finalize_response` / engine `flush()`.

---

### MEDIUM issues

#### M-SR-1: Scrolled-up rewrite path bypasses I-1 chokepoint
**File:** `hermes_cli/tui/response_flow.py:1258-1260`  
**Problem:** `write_with_source(new_text, new_plain)` called directly when scrolled-up, bypassing `commit_paragraph`. `_logical_index` and `_log_texts` diverge from widget state.  
**Fix:** Route through `commit_paragraph(new_text, new_plain, kind="prose")` or a dedicated `kind="rewrite_append"`.

#### M-SR-2: `_inline_emit_seen` survives across turn boundaries
**File:** `hermes_cli/tui/widgets/prose.py:75`; `response_flow.py:2240-2248`  
**Problem:** `flush()` clears `_dup_body_ring` but not the widget's `InlineProseLog._inline_emit_seen`. A legitimate re-emission of identical plain text in a later turn is silently dropped.  
**Fix:** Add `prose_log._inline_emit_seen.clear()` to `engine.flush()`.

#### M-SR-3: Pre-engine drain loop has no per-line exception handling
**File:** `hermes_cli/tui/widgets/renderers.py:636-641`  
**Fix:** Wrap `engine.process_line(buffered)` in `try/except Exception: _log.exception(...); continue`.

#### M-SR-4: `_recovery_happened` state causes `_prev_raw` corruption on exception
**File:** `hermes_cli/tui/response_flow.py:1894-1929`  
**Fix:** Only update `_prev_raw = raw` in the normal-completion path, not in the `finally` block (move it after the try).

#### M-SR-5: `_assert_log_invariant` I-3 check gated behind `_DUP_TRACE_ENABLED`
**File:** `hermes_cli/tui/response_flow.py:958-965`  
**Fix:** Promote the `_logical_index == len(_log_texts)` check out of trace-only gate; log at WARNING unconditionally on divergence.

#### M-SR-6: `_inline_emit_seen` Sub-fix B uses raw `plain` key (no `_ring_norm`)
**File:** `hermes_cli/tui/widgets/prose.py:116-122`  
**Fix:** Either close H-SR-3 (inline participates in `_dup_body_ring` with `_ring_norm`) and remove Sub-fix B, or import `_ring_norm` into `prose.py` and use it as the key.

---

### LOW issues

**L-SR-1** `response_flow.py:77-86` — rename `prose_separator` → `footnote_divider`  
**L-SR-2** `response_flow.py:2349-2367` — unicode math fallback has no "called on event loop only" assertion  
**L-SR-3** `response_flow.py:802` — `_emoji_mounts` cap not decremented on widget removal  
**L-SR-4** `body_renderers/streaming.py:113-118` — `except Exception: pass` should log at debug  
**L-SR-5** `body_renderers/streaming.py:534, 569-570` — `StreamingSearchRenderer._last_emitted_path` not reset on re-use  
**L-SR-6** `response_flow.py:175-177` — `_strip_trailing_emoji_shortcodes` should be `@lru_cache`

---

## Section 3: Input + Composer + Overlays

### HIGH issues

#### H-IC-1: Paste-in-flight lock never released on subprocess error or timeout
**File:** `hermes_cli/tui/input/widget.py:305-311`  
**Problem:** `safe_run` is invoked with only `on_success`; no `on_error`/`on_timeout` callbacks. When `xclip`/`wl-paste` errors or times out, `_handle_paste_result` never runs, `_paste_in_flight` stays `True`, and middle-click paste is permanently dead for the session.  
**Fix:** Pass `on_error=lambda exc, stderr: self._handle_paste_result("")` and `on_timeout=lambda elapsed: self._handle_paste_result("")` to `safe_run`.

#### H-IC-2: `_path_overlay_pending` never cleared on `_resolve_assist(NONE)` — overlay re-opens after dismiss
**File:** `hermes_cli/tui/input/widget.py:499-505, 521-526, 544-547`  
**Problem:** When `_resolve_assist(NONE)` runs (via dismiss, auto-dismiss, or `action_dismiss_autocomplete`), `_path_overlay_pending` is NOT cleared in the NONE branch. A debounced `on_path_search_provider_batch` firing after teardown sees `_path_overlay_pending=True` and re-promotes `assist=OVERLAY`, re-opening the overlay the user just dismissed.  
**Fix:** In `_resolve_assist`, after the `if target is AssistKind.NONE:` block, add `self._path_overlay_pending = False` and bump `_path_search_token`.

#### H-IC-3: History worker scheduling failure leaves in-memory list mutated without rollback
**File:** `hermes_cli/tui/input/_history.py:177-189`  
**Problem:** When `run_worker(...)` scheduling raises, the catch at line 184 logs but does NOT roll back `self._history.append(text)` at line 136. The in-memory history claims an entry that was never persisted to disk — ghost suggestions for the rest of the session.  
**Fix:** Call the same rollback logic (`self._history.pop()` + re-insert removed cap entry) in the except branch when scheduling fails.

#### H-IC-4: `_dismiss_skill_picker` calls `picker.dismiss()` — AttributeError crashes assist transition
**File:** `hermes_cli/tui/input/widget.py:453-460`  
**Problem:** `SkillPickerOverlay` has `dismiss_overlay` (from `ModalOverlayMixin`) and `action_dismiss_picker`, but no `dismiss()` method. `Widget.dismiss()` is the modal-screen result-return API, absent on plain widgets. The `AttributeError` propagates through `_resolve_assist`'s PICKER teardown branch and crashes the transition.  
**Fix:** Change to `picker.dismiss_overlay()`.

---

### MEDIUM issues

**M-IC-1** `widget.py:303-311` — concurrent middle-clicks before subprocess starts; document event-loop serialisation assumption  
**M-IC-2** `widget.py:863` — `_on_paste` clears lock unconditionally, cancels in-flight middle-click without stopping worker  
**M-IC-3** `overlays/_legacy.py:197-212` — `_focus_caller` not reset in SessionOverlay/ReferenceModal/ConfigOverlay after dismiss  
**M-IC-4** `_history.py:502-533` — subcommand completion: `_overlay_commands_only` not reset on empty-candidates path  
**M-IC-5** `_autocomplete.py:118-131` — `_dym_timer` rebind: race if timer fires in same tick  
**M-IC-6** `overlays/skill_picker.py:366` — `_flash_hint` called with 1 arg → TypeError swallowed  
**M-IC-7** *(withdrawn — InterruptOverlay timeout contract is correct)*  
**M-IC-8** `context_menu.py:269, 291` — stale token path leaves `--modal` CSS class; healed by existing `heal_stale_modal_entries`  
**M-IC-9** `services/_slash_parse.py:30-35` — unclosed-quote fallback not surfaced to user  
**M-IC-10** `input/_history.py:323-329` — `_rev_apply_match` swallows all exceptions; narrow to `AttributeError`

---

### LOW issues

**L-IC-1** `overlays/_modal_mixin.py:53-55` — BINDINGS declared but invisible; document as dead code  
**L-IC-2** `input/widget.py:1038-1049` — `_compute_mode` returns NORMAL during PICKER; document PICKER is ASSIST-axis  
**L-IC-3** `input/_constants.py:39` — Arabic bidi marks (LRM/RLM) stripped by `_sanitize_input_text`  
**L-IC-4** `input/_path_completion.py:258-278` — `_raw_candidates` not cleared per search  
**L-IC-5** `input/_history.py:91-118` — `_load_history` double-path; safe as-is  
**L-IC-6** `overlays/interrupt.py:804-847` — `on_key` unmatched key doesn't `event.prevent_default()` (intentional)  
**L-IC-7** `input/_history.py:135-136` — comment overstates safety claim  
**L-IC-8** `input/widget.py:492-554` — PICKER teardown asymmetry; document re-entry contract  
**L-IC-9** `input/widget.py:1177` — hardcoded `#A8D46E` fallback; verify matches DESIGN.md

---

## Section 4: Tool Block Subsystem

### HIGH issues

#### H-TB-1: `set_block_state` never called from production — settled state + adoption flash unwired
**File:** `hermes_cli/tui/services/tools.py:357-377`; `hermes_cli/tui/tool_blocks/_streaming.py:983-1038`  
**Problem:** `StreamingToolBlock.set_block_state()` is the only caller of `_arm_settled_timer()` and `_was_generated`. But `set_block_state` has **zero production callers** — only tests call it. In production: the settled timer never arms, `_was_generated` stays False, the LL-5 adoption flash never fires, and feedback's settled-suppression logic is unreachable. The entire settled-state perception budget is untested in integration.  
**Fix:** Have `ToolRenderingService._set_view_state` call `view.block.set_block_state(new)` after `set_axis(view, "state", new)` when `view.block` is a `StreamingToolBlock`. The `attach_stream_axis_watcher` hook in `_header.py` is the right extension point.

#### H-TB-2: `ResultKind` enum missing browser_*/SHELL/BINARY — concept v3.7 drift
**File:** `hermes_cli/tui/tool_payload.py:14-22`  
**Problem:** Concept v3.7 declares `KIND ∈ {shell, code, json, diff, table, log, search, empty, binary, text, browser_navigate, browser_snapshot, browser_console}`. `ResultKind` has only 8 values — missing BINARY, SHELL, BROWSER_NAVIGATE, BROWSER_SNAPSHOT, BROWSER_CONSOLE. Renderer classes for browser_* exist but routing bypasses the KIND axis via `ToolCategory` side-channel, violating "KIND drives renderer choice."  
**Fix:** Extend `ResultKind`; route classifier and `pick_renderer` through the new values. Or document explicitly (post-freeze) that browser_* are `ToolCategory` co-discriminants.

#### H-TB-3: Preemption flash fires after channel GC — KeyError reliance on race
**File:** `hermes_cli/tui/services/tools.py:1297-1319`  
**Problem:** The `"↩ replaced"` flash fires AFTER `_terminalize_tool_view(REMOVED)`. By then the widget may be GC'd and the per-block channel pruned from `FeedbackService._channels`. The fallback KeyError catch then tries the hint-bar channel, which works at runtime — but `getattr(panel, 'id', None)` can be None, producing an unregistered `"tool-header::None"` channel name.  
**Fix:** (1) Fire both flashes BEFORE `_terminalize_tool_view`. (2) Use `tool_call_id` as the canonical channel name, not `getattr(panel, 'id', None)`. (3) Expose `try_flash(channel, ...)` that returns `False` instead of raising `KeyError`.

#### H-TB-4: `PlanSyncBroker.bind_children` is dead code — broker facade never wired
**File:** `hermes_cli/tui/services/plan_sync.py:73-112`  
**Problem:** `PlanSyncBroker.bind_children`/`unbind_children`/`tick` are declared but `bind_children` has zero production callers. The group rollup facade is wired to nothing. Concept §ToolGroup/PlanSyncBroker (v3.7 NOTE) acknowledges this as documented drift but deferred.  
**Fix:** Either (a) wire `bind_children` into `ToolGroup.compose` / `on_tool_panel_completed` so the broker owns rollup, or (b) delete the dead facade and update concept to make `tool_group._recompute_group_state` the canonical owner.

---

### MEDIUM issues

**M-TB-1** `tool_group.py:166-168` — `_TERMINAL_GROUP_STATES` early-return absorbs DONE and CANCELLED; only ERR should be sticky  
**M-TB-2** `layout_resolver.py:476-497` — COMPLETING mapped same as DONE for HERO eligibility; concept says COMPLETING is transient  
**M-TB-3** `services/tools.py:134-149` — `error_category: Any | None` not typed as `ErrorCategory | None`; `error_kind: str | None` is a parallel unconstrained vocabulary  
**M-TB-4** `services/tools.py:1264-1320` — `user_kind_override` lost on retry/preemption; new view doesn't inherit override from prior view  
**M-TB-5** `services/tools.py:249-261` — `is_skill_tool` side-channel bypasses KIND axis; de-facto KIND without enum value  
**M-TB-6** `services/tools.py:1479-1498` — CANCEL transition skips classifier; KIND stays None on CANCELLED blocks  
**M-TB-7** `services/tools.py:1500-1524` — `mark_plan` parameter is dead code but semantically meaningful; misleading `_ = mark_plan` discard

---

### LOW issues

**L-TB-1** `tool_group.py:192-198` — `assert_exhaustive` in `_recompute_group_state` unreachable; move to final fallthrough  
**L-TB-2** `services/tools.py:217-222` — axis watcher failure lacks per-watcher identity in log; add `watcher.__qualname__`  
**L-TB-3** `services/tools.py:1180-1184` — `_pop_pending_gen_for` FIFO walk is O(n); replace with deque  
**L-TB-4** `services/tools.py:106, 1126-1127` — `_GUARDRAIL_LINE_RE` silent drop; no counter, no log  
**L-TB-5** `tool_panel/layout_resolver.py:488` — HERO width-gate `inp.width and ...` skips check at width=0; phantom HERO on first mount  
**L-TB-6** `services/tools.py:224-230` — `set_user_kind_override` docstring stale re: header-refresh trigger

---

## Section 5: Skin + Theme + Animation

### HIGH issues

#### H-STA-1: `unregister_skin_consumer` silently fails — `is` vs `==` on bound methods
**File:** `hermes_cli/tui/services/theme.py:72-79`  
**Problem:** `resolved is cb` tests identity; Python bound methods do NOT compare identical across attribute accesses (`widget.method is widget.method` → `False`). `unregister_skin_consumer` never matches any entry, so the registry leaks one entry per overlay/minimap mount cycle. Dead `WeakMethod` entries are skipped but never pruned — unbounded growth.  
**Fix:** Compare with `==` not `is` (or compare `(func, instance)` pairs from the `WeakMethod`). Also prune dead entries in `refresh_skin_consumers`.

#### H-STA-2: `register_skin_consumer` dedup also broken — duplicates accumulate on remount
**File:** `hermes_cli/tui/services/theme.py:64-69`  
**Problem:** Same `is` vs `==` bug on the register side. Each remount of any overlay adds a duplicate consumer; `refresh_skin_consumers` calls `_refresh_resolved_colors_for_skin_swap` N times per skin change where N = unmount cycles.  
**Fix:** Same equality fix; use a `name → entry` map to make dedup O(1).

#### H-STA-3: `_apply_skin` rollback reads `_source_path` outside `_source_lock` — hot-reload fingerprint race
**File:** `hermes_cli/tui/theme_manager.py:567-624`  
**Problem:** Snapshot of `_source_path/_source_mtime_ns/_source_digest` is taken under lock, then lock is dropped. On failure, rollback writes old path back outside lock. Watcher thread can stamp fresh fingerprints for the failed path between snapshot and rollback — next edit of that file is missed because mtime matches the stale-failed stamp.  
**Fix:** Perform the rollback write inside `_source_lock`, or use a `_load_in_progress` flag the watcher respects.

---

### MEDIUM issues

**M-STA-1** `animation.py:268-288` — `lerp_color_oklab` not endpoint-exact at t=0/1; round-trip through Oklab can produce ±1 channel offset  
**M-STA-2** `services/theme.py:98-107` — dead `WeakMethod` entries skipped but never pruned from `_skin_consumers` list  
**M-STA-3** `color_utils.py:110-122` — 3-digit `#abc` shorthand not warned; silently falls back to fallback cyan  
**M-STA-4** `sdf_morph.py:43-51, 92-113` — `bake_timeout_s` not honored when scipy is installed; scipy path has no deadline  
**M-STA-5** `services/theme.py:350-369` — `_apply_override_dict` except-block comment "warning logged above" is wrong; warning is logged below  
**M-STA-6** `animation.py:506-511` — `PulseMixin._pulse_start` fallback timer not covered by `ManagedTimerMixin`; leaks if `super().on_unmount()` is missing  
**M-STA-7** `anim_orchestrator.py:84-97` — partially-initialised engine returned when `on_mount` raises  
**M-STA-8** `color_utils.py:73-91` — `_clear_rgb_cached` (skin consumer) clears entire lru_cache on every skin swap regardless of token dependency

---

### LOW issues

**L-STA-1** `theme_manager.py:339`; `hermes.tcss:145` — `rule-accent-dim-color` declared but never consumed; dead token  
**L-STA-2** `services/theme.py` — `_skin_consumers_lock` is `RLock`; no reentrant path exists; downgrade to `Lock`  
**L-STA-3** `color_utils.py:56-64` vs `animation.py:200-203` — `_lerp_hex` uses `int()`, `lerp_color` uses `round()`; ±1 chroma divergence  
**L-STA-4** `animation.py:153-161` — `_warned_sine_periods.clear` is a builtin; each access creates new bound method; dedup fails (fixed by H-STA-2)  
**L-STA-5** `animation.py:114-137` — `_get_sine_table` warning message shows clamped period, not original  
**L-STA-6** `character_pacer.py:116-122` — `_stop_timer` logs at DEBUG; correct per teardown policy  
**L-STA-7** `theme_manager.py:927-948` — `_apply_hot_reload_payload` silent early return when `_source_path` is None; add debug log  
**L-STA-8** `animation.py:82-93` — `pulse_phase_offset` docstring claims `[0,1)` but not enforced  
**L-STA-9** `drawbraille_renderer.py:88-96` — `_apply_alpha` no early-return at `fade_in and alpha >= 1.0`

---

## Section 6: Test Coverage + Hygiene + Cross-Cutting

### HIGH issues

#### H-HY-1: `_legacy.py:635` — lint comment inside triple-quoted string, 33 DeprecationWarnings/run
**File:** `hermes_cli/tui/overlays/_legacy.py:635`  
**Problem:** `_HEADER_CHIPS = """\  # il-glyph-exempt: pre-DSR literal` — the `\` followed by space is NOT a comment; it's an invalid escape inside the triple-quoted string. Result: (1) Python 3.12 emits `DeprecationWarning: invalid escape sequence '\ '` 33× per `test_invariants.py` run (SyntaxError in Python 3.14); (2) The string `_HEADER_CHIPS` begins with `  # il-glyph-exempt: pre-DSR literal\n` — this lint comment is rendered in the user-visible "Header chips" help overlay. Existing `test_chip_legend.py` only checks positive substrings, missing the leak.  
**Fix:**
```python
# il-glyph-exempt: pre-DSR literal
_HEADER_CHIPS = """\
[bold]Header chips[/bold]
...
```
Add invariant: `assert "il-glyph-exempt" not in ToolPanelHelpOverlay._build_table()`.

#### H-HY-2: `partial_json.py` surrogate-pair logic entirely untested
**File:** `tests/tui/test_partial_json.py` (58 lines, 3 tests covering only `reset()`)  
**Problem:** `partial_json.py` has 258 lines with a 5-state machine, surrogate-pair handling (`_pending_high`, lines 213-248), JSON escape decoding, malformed-`\u` fallback, and cross-chunk needle matching. Zero tests cover: `😀` → 😀, lone surrogates → U+FFFD, two consecutive high surrogates, malformed `\u` fallback, `\n`/`\t`/`\b` escapes, stream chunk split mid-`\uXXXX`, cross-chunk needle match. Regression here silently breaks emoji rendering in streaming `write_file` tool args.  
**Fix:** Add `TestEscapes`, `TestSurrogates`, `TestCrossChunk` test classes.

#### H-HY-3: `WatchersService.on_status_compaction_progress` threshold/flag logic untested behaviourally
**File:** `hermes_cli/tui/services/watchers.py:346-382`  
**Problem:** `_compact_warn_flashed` and `_compaction_warn_99` flag state machine (warn-and-reset, crit bypass-cooldown, badge-threshold) is only covered by string-substitution tests that assert config key names, not behaviour. The same logic TDB-A-3 fixed; regression here is invisible.  
**Fix:** Add `test_watchers_compaction_flash.py` driving `on_status_compaction_progress` through 0.0→0.85→0.95→0.85→0.0 and asserting exact flash sequence and flag resets.

---

### MEDIUM issues

**M-HY-1** `widgets/bash_output_block.py:92-96` — `except Exception: pass` in `on_unmount`; narrow to `AttributeError` or add debug log  
**M-HY-2** `tests/tui/test_invariants.py:7610-7683` — `_IL8_SPECIFICITY_BASELINE` is non-tightening ratchet; ~72 entries with too much slack; add `make tighten-il8` step  
**M-HY-3** `widgets/input_legend_bar.py:50-52, 58-60, 124-126` — CSS-var failure during render logged at DEBUG (correct only for teardown); use `warning(exc_info=True)` for mid-render failures  
**M-HY-4** `services/watchers.py:43, 317, etc.` — compound justification token stuffing; replace with concrete reasons  
**M-HY-5** `tests/tui/test_invariants.py` — no gate detects `# il-*-exempt:` tokens inside string literals; add `test_no_il_exempt_inside_string_literal` AST walk  
**M-HY-6** `hermes_cli/tui/guardrail_signal.py:23` — `_GW_META_RE` flagged dead by `test_dead_code_sweep.py:274` (CORE-15); still present in production  
**M-HY-7** `hermes_cli/tui/perf.py:218-298` — `SuspicionDetector` escalation gates (severe/burst/consecutive/cooldown) untested  
**M-HY-8** `workspace_tracker.py:14` — `import ast` may be unused; verify with `grep -n "ast\." workspace_tracker.py`

---

### LOW issues

**L-HY-1** `services/tool_tips.py:14-16` — module-global mutable state with `reset()` not gated from production callers  
**L-HY-2** `completion_overlay.py:125`; `body_renderers/fallback.py:3` — two TODO/tracked items in production code; move to specs or resolve  
**L-HY-3** `tests/tui/test_partial_json.py:1` — docstring claims broad coverage but tests only `reset()`; rename or expand  
**L-HY-4** `widgets/turn_warning_banner.py:38, 41` — `il-glyph-exempt` justification uses non-vocab token "intentional"  
**L-HY-5** Multiple files — `il-*-exempt` comments inside docstrings (not string literals; no DeprecationWarning but same authoring mistake)  
**L-HY-6** `pyproject.toml` — no `filterwarnings = error::DeprecationWarning:hermes_cli.*` policy; Python 3.14 will promote to SyntaxError  
**L-HY-7** `io_boundary.py:650-653` — `_is_exempted` 2-char reason boundary not tested

---

## Totals by priority

| Priority | AS | SR | IC | TB | STA | HY | **Total** |
|----------|----|----|----|----|-----|----|-----------|
| HIGH     | 5  | 4  | 4  | 4  | 3   | 3  | **23**    |
| MEDIUM   | 12 | 6  | 10 | 7  | 8   | 8  | **51**    |
| LOW      | 10 | 6  | 9  | 6  | 9   | 7  | **47**    |
| **Total**| 27 | 16 | 23 | 17 | 20  | 18 | **121**   |

---

## Spec roadmap

| Spec | Issues addressed | Domain | Est. tests |
|------|-----------------|--------|-----------|
| AUD-A | H-SR-1..4, M-SR-1/2/6 | Streaming inline path | 28 |
| AUD-B | H-IC-1..4, M-IC-6/9 | Input composer | 22 |
| AUD-C | H-AS-1..5, M-AS-4/11 | Core app + services | 22 |
| AUD-D | H-TB-1/3/4, M-TB-3/4 | Tool block wiring | 24 |
| AUD-E | H-STA-1/2/3, M-STA-2/6 | Theme registry | 14 |
| AUD-F | H-HY-1..3, M-HY-5/6 | Hygiene + test coverage | 18 |
