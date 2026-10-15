# Overlay/Modal/Popup Audit — 2026-05-18 (partial_overlays)

**HEAD:** `fc7975c38`
**Scope:** `hermes_cli/tui/overlays/*`, `widgets/overlays.py`, `tools_overlay.py`, `preview_panel.py`, `min_size_overlay.py`, `tooltip.py`, `services/browse.py`, `browse_minimap.py`.
**Out of scope (AUD3-OW closed):** all H-OW/M-OW/L-OW issues already implemented.

---

## HIGH

### H-OV2-1 — MinSizeBackdrop never pops from modal stack
**Location:** `hermes_cli/tui/app.py:1192-1200`, `hermes_cli/tui/min_size_overlay.py:78-105`, `hermes_cli/tui/overlays/_modal_mixin.py:115-130`
**Problem:** `MinSizeBackdrop` sets `_push_modal_on_mount = False`. `_apply_min_size_overlay` mounts the backdrop and **manually** calls `self.push_modal(backdrop)` (app.py:1195) but never sets `backdrop._modal_registered = True`. When the terminal grows past the threshold, `bd.remove()` fires `ModalOverlayMixin.on_unmount` (line 115), which gates `pop_modal` on `if self._modal_registered:` — that flag is still `False`. **Result: the backdrop instance remains in `_modal_stack` forever**, kept as `--modal-suppressed` after subsequent pushes, and forces `_modal_stack[-1].remove_class("--modal-suppressed")` calls in `push_modal`/`pop_modal` to operate on a dead widget. The contract comment at app.py:1200 ("ModalOverlayMixin.on_unmount handles pop_modal") is wrong.
**Fix:** In `_apply_min_size_overlay`, after `self.push_modal(backdrop)`, set `backdrop._modal_registered = True`. (Or: move the manual push into `MinSizeBackdrop.on_mount` and unset `_push_modal_on_mount=False` — but the current pattern is salvageable with one line.)
**Test:** `tests/tui/test_min_size_overlay_lifecycle.py::test_min_size_backdrop_pops_on_resize_grow` — mount on small terminal → assert `len(app._modal_stack) == 1` → resize back up → assert `app._modal_stack == []`.

### H-OV2-2 — BrowseMinimap stranded after session-resume; minimap permanently disappears
**Location:** `hermes_cli/tui/app.py:2295-2308` (`handle_session_resume`), `hermes_cli/tui/services/browse.py:80-103`
**Problem:** `handle_session_resume` calls `panel.remove_children()` on `OutputPanel` (app.py:2301), which removes the docked-right `BrowseMinimap` along with all turn widgets. The `app._browse_minimap` flag is never reset. On the next `on_browse_mode(True)` (browse.py:61), the gate `getattr(app, "_browse_minimap", False) is not True` evaluates to `False` (flag still `True`), so `_mount_minimap` is skipped. The minimap is gone until app restart.
**Fix:** In `handle_session_resume` (or `BrowseService.reset_for_session_resume`), reset `app._browse_minimap = False` before/after `OutputPanel.remove_children`. Add an `app._browse_minimap = False` line in `reset_for_session_resume`.
**Test:** `tests/tui/test_browse_minimap_session_resume.py::test_minimap_remounts_after_resume` — enter browse → minimap mounts → trigger `handle_session_resume` → re-enter browse → `app.query_one(BrowseMinimap)` succeeds.

### H-OV2-3 — TooltipMixin race: leave-during-show leaks an orphan tooltip
**Location:** `hermes_cli/tui/tooltip.py:73-141`
**Problem:** `_show_tooltip` runs synchronously but acquires DOM (`self.app.screen.mount(t)`) inside a `try/finally` that flips `_tooltip_inflight`. Sequence: (1) timer fires `_show_tooltip`; sets `_tooltip_inflight=True`; computes layout. (2) Mouse leaves → `on_mouse_leave` (line 87) clears `_tooltip_timer` and calls `_dismiss_tooltip` — at that moment `_tooltip_widget is None` (mount hasn't run yet), so it's a no-op. (3) `_show_tooltip` resumes, runs `self.app.screen.mount(t)`, stores `_tooltip_widget = t`. **The tooltip is mounted with no host hover relationship and no scheduled dismiss.** Next mouse-enter on the same widget calls `_dismiss_tooltip` first (line 103) — that path actually heals — but if the user never re-enters the widget the tooltip stays visible until host unmount. Real-world: rapid mouse moves over `_CopyBtn` / `SeekBar` / `InlineThumbnail` leave a sticky tooltip.
**Fix:** In `on_mouse_leave`, if `_tooltip_inflight`, set a `_dismiss_pending = True` flag; in the `finally` block of `_show_tooltip`, if `_dismiss_pending`, call `_dismiss_tooltip()` and clear the flag. (Alternative: check `_tooltip_inflight` and `not self.has_pseudo_class("hover")` at the end of `_show_tooltip` and dismiss.)
**Test:** `tests/tui/test_tooltip_race.py::test_leave_during_show_dismisses_orphan` — fast-forward timer past `_TOOLTIP_DELAY` while leave fires mid-mount; assert no Tooltip remains in `app.screen.children`.

---

## MEDIUM

### M-OV2-1 — InterruptOverlay preempt resume loses original focus caller
**Location:** `hermes_cli/tui/overlays/interrupt.py:387-407, 495-557`
**Problem:** On preempt: `_teardown_current` (line 495) restores focus and clears `_focus_caller = None` (line 538). The prior payload is re-queued. When that prior payload is later activated via `_activate`, `_capture_focus_caller()` (line 407) reads `self.app.focused` — which is whatever the teardown's focus restore moved focus to (HermesInput or stale target), **not** the widget that originally held focus before the first interrupt. After the resumed payload resolves, focus restore goes to HermesInput regardless of where the user was.
**Fix:** Store the original `_focus_caller` on the payload (`payload._focus_caller_on_first_show = self._focus_caller`) before clearing during preempt teardown; in `_activate`, if `payload._focus_caller_on_first_show` is set, restore it into `self._focus_caller` instead of capturing fresh.
**Test:** `tests/tui/test_interrupt_preempt_focus.py::test_preempted_payload_resumes_original_caller` — focus widget A → present clarify → preempt with sudo → resolve sudo → resolve clarify → assert app.focused is A.

### M-OV2-2 — `_workspace_auto_suppressed` flag set but never read
**Location:** `hermes_cli/tui/overlays/reference.py:686-692`
**Problem:** `WorkspaceOverlay.action_dismiss` sets `app._workspace_auto_suppressed = True` and calls `app._sync_workspace_polling_state()`. `_workspace_auto_suppressed` has **zero readers** in the codebase (verified by repo-wide grep). Either suppression is broken (polling never honours the user-dismiss) or the flag is dead code. Behaviour is ambiguous.
**Fix:** Decide: either delete the assignment (and document polling state instead checks `--visible`) or wire `WatchersService._sync_workspace_polling_state` to read the flag and gate polling. Pick one.
**Test:** Depends on resolution. If wired: `tests/tui/test_workspace_auto_suppress.py::test_user_dismiss_pauses_polling`.

### M-OV2-3 — ToolsScreen `on_unmount` cancels tasks without awaiting; teardown races event loop
**Location:** `hermes_cli/tui/tools_overlay.py:447-461`
**Problem:** `on_unmount` calls `task.cancel()` on `_rebuild_task` and `_filter_task` but never awaits cancellation. The tasks may have outstanding `listview.append()` or `query_one(...)` calls scheduled, which then fire on a Screen that has begun unmounting. The exception path is silent (Screens swallow late DOM mutations) but produces visible "(no matching tool calls)" flickers on rapid open/close.
**Fix:** Convert `on_unmount` to `async def` and await cancellation:
```python
async def on_unmount(self) -> None:
    for task in (self._rebuild_task, self._filter_task):
        if task and not task.done():
            task.cancel()
            try: await task
            except (asyncio.CancelledError, Exception): pass
    ...
```
**Test:** `tests/tui/test_tools_screen_lifecycle.py::test_open_close_no_task_leak` — open ToolsScreen, dismiss immediately, run one event loop tick; assert `asyncio.all_tasks()` contains no `tools_overlay.*` task.

### M-OV2-4 — PreviewPanel `watch_candidate(None)` does not cancel in-flight worker
**Location:** `hermes_cli/tui/preview_panel.py:108-114, 162-216`
**Problem:** `_load_preview` is decorated `@work(thread=True, exclusive=True, group="preview")`. When `candidate` is set to None, `watch_candidate` calls `_clear_cached_state()` and `self.clear()` — but does **not** trigger a new worker call, so the existing in-flight worker keeps running and posts `PreviewReady`/`PlainReady` with stale `abs_path`. `_candidate_matches` (line 121) returns False because `self.candidate is None`, so the messages are dropped — correct behaviour, but the worker still consumes I/O bandwidth reading a file the user has dismissed. On slow disks, rapid arrow-key navigation creates lingering syscalls.
**Fix:** In `watch_candidate(None)`, call `self.workers.cancel_group(self, "preview")` (Textual API) before clearing state.
**Test:** `tests/tui/test_preview_panel_cancel.py::test_clearing_candidate_cancels_worker` — set candidate, set None, assert worker is `is_cancelled`.

### M-OV2-5 — InterruptOverlay `dismiss_overlay` with no payload + registered slot: no focus restore
**Location:** `hermes_cli/tui/overlays/interrupt.py:338-364`
**Problem:** When `_current_payload is None` but `_modal_registered is True` (edge case: external code force-pushed without payload, or `_activate` raised before payload was set), `dismiss_overlay` pops the modal but never calls `_restore_focus_to()`. Focus is left on the suppressed sibling of whatever pushed the slot, which may be the overlay's own stash.
**Fix:** In the `_modal_registered` branch (lines 354-359), after `pop_modal`, call `target = self._restore_focus_to(); if target: target.focus()`.
**Test:** `tests/tui/test_interrupt_no_payload_dismiss.py::test_dismiss_restores_focus`.

### M-OV2-6 — `dismiss_all_info_overlays` re-uses `widget.has_class("--modal")` after `dismiss_overlay()` removed it
**Location:** `hermes_cli/tui/services/context_menu.py:437-470`
**Problem:** Loop iterates `for widget in app.query(cls)`. If the widget is visible and `dismiss_overlay()` succeeds, `--visible` and `--modal` are stripped; the next iteration of the same widget in the SAME `app.query(cls)` result list re-checks `has_class("--visible")` (line 438) → False → falls to elif `has_class("--modal")` (line 447) → also now False (just stripped). Branches resolve correctly, but if `dismiss_overlay()` raises mid-call (between removing `--visible` and `--modal`), the widget is in a partial state and the `elif` runs the "stale entry" path even though the dismiss was deliberately attempted. The "healing" warning fires falsely.
**Fix:** Cache `was_visible = widget.has_class("--visible")` before the try/except; only run the "stale" elif when `not was_visible`.
**Test:** `tests/tui/test_dismiss_all_partial_failure.py::test_dismiss_raise_does_not_trigger_heal`.

### M-OV2-7 — SkillPickerOverlay BINDINGS missing `dismiss` action; relies on `action_dismiss_picker`
**Location:** `hermes_cli/tui/overlays/skill_picker.py:102-107, 431-433`
**Problem:** Mixin `BINDINGS` is invisible to Textual (mixin docstring at `_modal_mixin.py:47-50` confirms). SkillPickerOverlay defines `Binding("escape", "dismiss_picker", ...)` and `action_dismiss_picker`. Other overlays declare `Binding("escape", "dismiss", ...)` and `action_dismiss`. Inconsistent — if a slash-command or external code calls `picker.dismiss()` (the public verb), there is **no** `dismiss` method on SkillPickerOverlay. It relies entirely on `action_dismiss_picker` from the binding, plus the mixin's `dismiss_overlay()`. Maintenance hazard.
**Fix:** Add `def dismiss(self) -> None: self.action_dismiss_picker()` as a public alias, matching the convention in `ReferenceModal.dismiss` (reference.py:133), `ConfigOverlay.dismiss` (config.py:338), `KeymapOverlay.dismiss` (overlays.py:465).
**Test:** `tests/tui/test_skill_picker_public_dismiss.py::test_dismiss_public_method_exists`.

### M-OV2-8 — BrowseMinimap `_viewport_rect_enabled` read once at mount, never refreshed on config change
**Location:** `hermes_cli/tui/browse_minimap.py:56-58, 122-145`
**Problem:** Mount reads `app._browse_minimap_viewport_rect` into instance flag at line 57. Subsequent config changes via `/config` or runtime toggles don't update the cached flag — minimap continues to render with the stale value until the widget is unmounted and remounted (rare; only on toggle minimap off → on).
**Fix:** Either re-read on every `render_line` (cheap getattr) or subscribe to a config-change hook. Re-reading is simpler.
**Test:** `tests/tui/test_browse_minimap_config_live.py::test_viewport_rect_toggle_visible_immediately`.

### M-OV2-9 — ConfigOverlay `show_overlay` re-entry does not refocus on second call
**Location:** `hermes_cli/tui/overlays/config.py:222-241`
**Problem:** Line 224 returns early on `if self.has_class("--visible"): return`. Tabs are not switched, focus is not moved. If a slash command opens the overlay on a different tab while already visible (e.g. `/skin` after `/model`), the `tab=` argument is silently dropped.
**Fix:** Allow tab change on re-entry: if visible and `tab != self.active_tab`, set `self.active_tab = tab` and refocus, before the early-return.
**Test:** `tests/tui/test_config_overlay_reopen.py::test_reopen_switches_tab`.

### M-OV2-10 — InterruptOverlay `present(replace=True)` border-flash races teardown
**Location:** `hermes_cli/tui/overlays/interrupt.py:267-283, 992-1002`
**Problem:** `present(replace=True)` calls `_teardown_current(resolve=False)` (line 268) which sets `display = False` (line 540) and removes `--visible` (line 530). Then line 272 calls `self._flash_replace_border()` which adds `--flash-replace` and starts a 0.3s timer. The flash is mounted on the now-invisible overlay; when `call_after_refresh(_activate)` fires (line 280), `--visible` is re-added, but `--flash-replace` may have already been removed by the 0.3s timer before the user sees the new content. Visual feedback unreliable on slow tick.
**Fix:** Either move `_flash_replace_border()` into the post-`call_after_refresh` callback chain, or extend the flash timer to 0.6s and start it AFTER `_activate` completes.
**Test:** `tests/tui/test_interrupt_replace_flash.py::test_flash_visible_after_replace`.

### M-OV2-11 — KeymapOverlay `on_resize` runs full layout recompute even when threshold not crossed
**Location:** `hermes_cli/tui/widgets/overlays.py:425-436`
**Problem:** `on_resize` early-returns when hidden (line 427). When visible, `crosses_threshold(self._last_resize_w, w, 80)` correctly gates the `_update_content` call — but `self._last_resize_w = w` is **unconditionally** written even when the threshold wasn't crossed and content unchanged. This is fine for correctness, but `on_resize` also runs on every cell-width change (Textual posts per-cell `Resize`), so the assignment is hot. Minor perf nit; logic correct.
**Fix:** None required, but consider an early return at line 425 if `w == self._last_resize_w`.
**Test:** N/A (perf).

### M-OV2-12 — ToolsScreen `action_jump_to_panel` dismisses BEFORE building `_after_pop` closure that captures `self.app`
**Location:** `hermes_cli/tui/tools_overlay.py:727-771`
**Problem:** Line 732 calls `self.dismiss_overlay()` (pop_screen) → screen begins unmounting. Line 771 schedules `self.app.call_later(_after_pop)`. The closure captures `self.app`. By the time `_after_pop` runs, `self.parent` may be None and `self.app` accesses can raise `NoActiveAppError` if no other Screen is on top. The internal try/except at lines 735-769 catches the failure but **silently** — no `_log` call. User sees no jump and no error.
**Fix:** Capture `app = self.app` before `dismiss_overlay()` and use the local `app` in the closure. Add `_log.warning(...)` in the outer except (line 768).
**Test:** `tests/tui/test_tools_screen_jump.py::test_jump_after_dismiss_logs_on_error`.

---

## LOW

### L-OV2-1 — `ModalOverlayMixin.BINDINGS` comment says "dead — kept as documentation"
**Location:** `hermes_cli/tui/overlays/_modal_mixin.py:56-58`
**Problem:** A literal `BINDINGS = [...]` attribute is defined and labelled "dead — kept as documentation of intent only." Future maintainer reads this and may believe Textual ignores ALL mixin BINDINGS; in fact, only DOMNode merge skips it, but any future refactor (e.g. making the mixin a DOMNode) would silently activate this binding.
**Fix:** Replace the attribute with a module-level constant `_DOCUMENTED_ESC_BINDING = Binding(...)` and reference it in subclass BINDINGS, OR delete the attribute and keep only the comment.
**Test:** None.

### L-OV2-2 — PreviewPanel `_render_syntax` swallows binary fallback path's exception twice
**Location:** `hermes_cli/tui/preview_panel.py:146-154`
**Problem:** Falls back to `renderable = head` (plain text) on Syntax exception. The `self.clear(); self.write(renderable)` then writes raw text — but `RichLog` is created `markup=False, wrap=False`, so this is safe. Comment says "WID2-16: fall back to plain text" — correct. Just verbose.
**Fix:** None; documentation-only.
**Test:** N/A.

### L-OV2-3 — `ReferenceModal.dismiss_overlay` reads `is_attached` via getattr with default of `is_mounted`
**Location:** `hermes_cli/tui/overlays/reference.py:128`
**Problem:** `if getattr(target, "is_attached", target.is_mounted):` — Textual 8.x renames `is_attached` to `is_mounted`. The getattr fallback path eagerly calls `target.is_mounted` even when `is_attached` exists. Should be lazy: `if getattr(target, "is_attached", None) or target.is_mounted`. Cosmetic; both attrs exist on a mounted widget.
**Fix:** Simplify to `target.is_mounted`.
**Test:** None.

### L-OV2-4 — InterruptOverlay queue depth cap log uses `_log.warning` but no metric
**Location:** `hermes_cli/tui/overlays/interrupt.py:303-311`
**Problem:** `_MAX_QUEUE_DEPTH = 8` reached → `_log.warning("InterruptOverlay queue cap hit; dropped %s", dropped.kind)`. No counter/metric to observe systemic queue overflow.
**Fix:** Either bump to `_log.error` or emit a `Notify` via `app._flash_hint` so the user sees that interrupts were silently dropped.
**Test:** `tests/tui/test_interrupt_queue_overflow.py::test_drop_flashes_hint`.

### L-OV2-5 — `BrowseMinimap.on_unmount` calls `super().on_unmount()` plainly; widget base has no on_unmount
**Location:** `hermes_cli/tui/browse_minimap.py:77-78`
**Problem:** `super().on_unmount()` raises AttributeError per the `super-chain-safe-getattr` pattern (`reference_textual_impl_gotchas.md`). The exempt comment at line 48 covers `on_mount` but the explicit `super().on_unmount()` call at line 78 is a different line, no exempt. The il-super-chain gate may flag it on the next gate pass; the actual production behaviour just raises silently inside Textual's unmount dispatch and gets logged at debug.
**Fix:** `parent_fn = getattr(super(), "on_unmount", None); parent_fn and parent_fn()`. Match the pattern used at `_modal_mixin.py:137-139`.
**Test:** Invariant gate widening (next IL pass).

### L-OV2-6 — `Tooltip.render()` returns plain str, no Rich markup
**Location:** `hermes_cli/tui/tooltip.py:37-38`
**Problem:** `render() -> str` returns `self._text` — markup is not parsed; `[bold]` etc. shows literally. Most callers pass plain strings, but `InlineThumbnail` may want styled hints.
**Fix:** Either document plain-text-only, or accept Rich-renderable and pass through.
**Test:** None.

### L-OV2-7 — `_substring_search` casefold called per entry; could be hoisted
**Location:** `hermes_cli/tui/widgets/overlays.py:105-127`
**Problem:** Function casefolds `query` once (line 105) — fine. But inside the loop, `entry.search_text.casefold()` runs on every iteration. For large `_index` (hundreds of turns), this dominates. Move casefold into `_TurnEntry` init or cache on first access.
**Fix:** Add a cached `search_text_cf` property to `_TurnEntry`.
**Test:** Bench-only; skip.

### L-OV2-8 — `MinSizeBox.update_size` silently ignores message format error
**Location:** `hermes_cli/tui/min_size_overlay.py:52-63`
**Problem:** `except Exception:` is logged at debug but swallowed. If `_terminal_size_message` raises (e.g. token import failure during early init), the user sees stale dimensions in the overlay banner with no indication.
**Fix:** Re-raise after first log, or log at WARNING with `exc_info=True`. Most likely correct as-is; cosmetic.
**Test:** None.

### L-OV2-9 — ConfigOverlay model-list "loading…" placeholder may persist if worker silently fails
**Location:** `hermes_cli/tui/overlays/config.py:431-447, 505-518`
**Problem:** `_populate_model_list` shows `["⟳ loading…"]` placeholder and dispatches a worker. The worker logs at WARNING on failure (line 513) but never updates the model list. Placeholder persists until next provider switch. Users see an indefinite spinner.
**Fix:** On worker error, schedule `safe_call_from_thread(self.app, self._populate_model_list, provider, current, ["(error — see log)"])` so the placeholder is replaced.
**Test:** `tests/tui/test_config_model_fetch_error.py::test_placeholder_replaced_on_fetch_failure`.

### L-OV2-10 — `Tooltip` widget never sets `can_focus=False`
**Location:** `hermes_cli/tui/tooltip.py:17-38`
**Problem:** Tooltip inherits from `Widget` without setting `can_focus = False`. Mouse-click on the tooltip could in theory steal focus (Textual default for plain Widget is `can_focus=False`, but it's not explicit). Defensive coding.
**Fix:** Add `can_focus = False` to the class.
**Test:** None.

---

## Summary

3 HIGH (modal stack leak on MinSizeBackdrop, browse minimap session-resume regression, tooltip leave-during-show race), 12 MED (focus caller loss on preempt resume, dead `_workspace_auto_suppressed` flag, ToolsScreen task cancel without await, PreviewPanel worker cancellation gap, etc.), 10 LOW (mostly cosmetic). Bias: stack/lifecycle correctness over visual polish. Each issue cites the exact file:line vs HEAD `fc7975c38`.
