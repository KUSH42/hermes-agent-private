# TUI Deep Audit v3 — Composer / Input / Overlays / Modal arbiter

**Date:** 2026-05-14
**Slice:** `hermes_cli/tui/input/`, `hermes_cli/tui/overlays/`, `completion_context.py`, `completion_list.py`, `completion_overlay.py`, `context_menu.py`, `min_size_overlay.py`, `fuzzy.py`, `pane_manager.py`, `messages.py`.
**Baseline:** all of v1 + Spec 11 (modal arbiter consistency) + Spec 17 (WID2-*) implemented; TAUD-5/6/7/13 implemented; MOD-R1..R5 landed.
**Focus:** survivors of prior assist/modal/ghost passes + regressions introduced by Spec 17 fixes + new gaps not previously surfaced.

---

## CMO3-1 [HIGH] `_open_skill_picker` blocks the picker when `MinSizeBackdrop` (non-focus-capturing) is on the stack
**Location:** `app.py:739-769` (relevant call from `input/widget.py:384`)
**Problem:** The new top-of-stack guard at `app.py:755-760` reads `top = self.top_modal()` and blocks if `top` is not a `SkillPickerOverlay`. After Spec 11 / WID-7, `MinSizeBackdrop` participates in the modal stack but is explicitly non-focus-capturing (`has_focus_capturing_modal()` exempts it). `_open_skill_picker` does NOT consult that exemption — it consults raw `top_modal()`. Result: while the terminal is briefly too small (or while the backdrop's removal is pending its `AwaitRemove`), typing `$` returns `False` from `_open_skill_picker`, which then falls into the rollback branch at `input/widget.py:388-401` (`self.assist = AssistKind.NONE` direct write — permitted but unexpected because the input was NOT actually in PICKER yet — `_resolve_assist` runs the rollback after we've already torn down everything).
**Why it bites:** Two distinct hazards. (a) During an active backdrop, `$` is silently a no-op; user sees nothing happen on a keystroke. (b) The rollback ALSO dismisses the (nonexistent) picker, runs `update_suggestion()`, and overwrites the `suggestion` reactive. Hard to debug in test/headless contexts where `MinSizeBackdrop` may linger across frames.
**Fix sketch:** In `_open_skill_picker`, replace `top = self.top_modal()` with a check that ignores non-focus-capturing entries: iterate `_modal_stack` reversed, skipping `(WorkspaceOverlay, MinSizeBackdrop)` entries, blocking only on the first focus-capturing one. Or call `has_focus_capturing_modal()` first and short-circuit when False.
**Test sketch:** Push `MinSizeBackdrop` onto stack, invoke `_open_skill_picker(seed_filter="x")` → assert it mounts and returns True. With an `InterruptOverlay` on top of `MinSizeBackdrop`, assert it returns False.

---

## CMO3-2 [HIGH] Stale path-batch arrival resets user's `highlighted` selection
**Location:** `completion_list.py:337-354` (`watch_items`); `input/_path_completion.py:237-271` (`on_path_search_provider_batch` calls `_push_to_list`).
**Problem:** Every walker batch calls `_push_to_list(ranked)` which sets `clist.items = new_items`. The list's `watch_items` unconditionally runs `self.highlighted = 0 if new else -1`. If the user pressed Down (highlighted=3) and a slower walker batch arrives, the watcher slams highlighted back to 0. The dedup guard at `_push_to_list:282` (`if new_items == clist.items and new_query == clist.current_query: return`) only short-circuits when nothing changed — any reranking-induced reorder bypasses it.
**Why it bites:** Visible flicker and lost selection during multi-batch path searches (typical for large repos where batches arrive across several hundred ms). User-perceived "the highlight jumps back to the top by itself."
**Fix sketch:** In `watch_items`, preserve highlighted when `old` had items AND the previously-highlighted candidate (by `display` or insert_text) is present in `new`. Reset to 0 only on transition from empty→non-empty.
**Test sketch:** Two-batch arrival with a common candidate; press Down between batches; assert highlighted points to the same candidate after the second batch lands.

---

## CMO3-3 [HIGH] `_handle_paste_result` re-enters `insert_text` after middle-click while disabled mid-flight is racy
**Location:** `input/widget.py:241-245`
**Problem:** Middle-click pastes via `safe_run` with an asynchronous callback `_handle_paste_result`. By the time the subprocess returns, the composer may have been locked (`disabled=True`) or unmounted. The guard is `if not self.is_mounted or self.disabled: return` — good — but the `safe_run` call at `on_click` runs with no token/cancellation: if the user middle-clicks twice rapidly (or switches modes between clicks), both subprocesses fire and both callbacks may run after the second one's lock arrives, inserting stale primary-selection content into the recently-unlocked composer.
**Why it bites:** Rare but reproducible — second paste fires after composer is re-enabled and inserts text from the FIRST middle-click selection (which by then may not match the user's expectation).
**Fix sketch:** Stamp a monotonic `_paste_token` on `on_click` and capture it inside `_handle_paste_result`; bail if token changed. Or cancel the previous `safe_run` via the existing workers/groups API.
**Test sketch:** Mock `safe_run` to invoke callback after a delay; fire two clicks; assert only the second's output is inserted.

---

## CMO3-4 [HIGH] `ContextMenu.on_blur` → `dismiss()` re-entry via mid-show coroutine race
**Location:** `context_menu.py:208-294`, `340-342`
**Problem:** `show()` is `async` and has two `await` points (children removal and `mount`). It pushes the modal stack BEFORE the first await (good — WID2-8). However, `on_blur` fires synchronously whenever the menu's focus is lost; if focus is lost during the awaits (e.g., the user clicks a different widget mid-show), `on_blur` → `dismiss()` → `dismiss_overlay()` runs, removes `--visible` and `--modal`, pops the stack. Then the original `show()` coroutine resumes past `await self.mount(...)` and (a) checks `self._show_token != my_token` — passes, since token wasn't bumped — (b) sets `self._prev_focus = prev_focus`, `add_class("--visible")`, `self.focus()`. Result: the menu re-appears with `--visible` but NO `--modal` and NOT on the stack. Now Esc misroutes (`dismiss_top_modal` doesn't see it).
**Why it bites:** Pathological but real on slow systems. UX symptom is a phantom context menu that has lost its modal contract.
**Fix sketch:** After the second `if self._show_token != my_token: return` guard at line 284, also abort if `"--visible"` is NOT already present OR `"--modal"` was removed (i.e., somebody dismissed mid-show). Or bump `_show_token` from `dismiss_overlay()` to invalidate any in-flight coroutine.
**Test sketch:** Patch `_ContextItem`/`_ContextSep` mount to introduce a delay; fire `show()` then `dismiss()`; await; assert menu is hidden and `_modal_stack` is empty.

---

## CMO3-5 [MED] `_handle_paste_result` insert_text bypasses ghost / autocomplete state machine
**Location:** `input/widget.py:241-245`
**Problem:** `insert_text` calls `self.insert(text)` — TextArea.insert fires `on_text_area_changed`, which recomputes `_mode` and `_update_autocomplete`. But ghost suggestion state (`assist=GHOST`, `self.suggestion`) is NOT cleared on paste; if the user had a ghost suggestion before middle-click, it persists past the paste, then `update_suggestion()` is called only at the end of `on_text_area_changed` via the `if not self._rev_mode and self.assist is not AssistKind.OVERLAY` branch. For the middle-click path this *does* run, but for `FilesDropped` path which calls `load_text("")` *afterwards* (`widget.py:733`), `_resolve_assist` is never invoked, so a stale ghost reactive (`assist=GHOST`) can survive a file drop.
**Why it bites:** Visible ghost label hanging around after a file drop; small but reproducible UX glitch.
**Fix sketch:** In the `FilesDropped` branches at `widget.py:534, 732`, route through `_resolve_assist(AssistKind.NONE)` instead of (or in addition to) `load_text("")`.
**Test sketch:** Set up a history matching ghost, then dispatch a `FilesDropped`; assert `self.assist == AssistKind.NONE` and `self.suggestion == ""` after the drop.

---

## CMO3-6 [MED] `action_undo` swallows TextArea undo silently when WatchersService present but `_last_drop_undo_state is None`
**Location:** `input/widget.py:1018-1037`
**Problem:** `action_undo` first does `query_one(WatchersService)`; on success, checks `state = ws._last_drop_undo_state`. If `state is None`, falls through to `super().action_undo()` — good. BUT the structure has `return` only inside the `state is not None` branch and inside the `except`. In the path where `query_one` succeeds and state is None, control reaches `super().action_undo()` correctly via fall-through. Acceptable on close read. Real issue: `_last_drop_undo_state` is read across threads (WatchersService writes it from a worker) without a lock or copy. Race: between read and tuple-unpack on the next line, the worker could rewrite it.
**Why it bites:** Rare — only when a drop callback races with the user's Ctrl+Z press. Symptom: `prior_text, prior_attached = state` raises `TypeError` if state was reset to None between the truthiness check and the unpack.
**Fix sketch:** Snapshot once: `state = ws._last_drop_undo_state; if state is None: super().action_undo(); return`. Already mostly correct — just guard against the race by making `state` a local snapshot before any other reads.
**Test sketch:** Stub `ws._last_drop_undo_state` as a property that toggles to None on second access; press undo; assert no exception.

---

## CMO3-7 [MED] `dismiss_top_modal` exception fallback double-pops on partial dismissal
**Location:** `app.py:706-720`
**Problem:** WID2-18 introduced a fallback `pop_modal(top)` when `dismiss_overlay()` raises. But `dismiss_overlay()` may have already partially completed (e.g., a permanent-widget override that hit an exception AFTER calling `pop_modal(self)`). The fallback then calls `pop_modal(top)` again, which the new `pop_modal` correctly no-ops on `ValueError`. So far so good. BUT: focus restoration was likely also skipped. The user is left with no modal on stack AND no focus on `HermesInput` — `HermesInput.can_focus` is True but nothing is focused.
**Why it bites:** Composer becomes unresponsive (keys go to app-level handlers); user must click the composer.
**Fix sketch:** In the fallback branch, also attempt `self.query_one(HermesInput).focus()` to guarantee a focus target after a botched dismissal.
**Test sketch:** Mock an overlay's `dismiss_overlay` to raise mid-call; press Esc; assert `HermesInput` has focus afterward.

---

## CMO3-8 [MED] `InterruptOverlay.dismiss_overlay` when no current payload still calls `pop_modal` unconditionally
**Location:** `overlays/interrupt.py:324-342`
**Problem:** `dismiss_overlay()` branches on `_current_payload`. The "no active payload" branch calls `remove_class("--modal")` + `pop_modal(self)`. But `InterruptOverlay` is `_push_modal_on_mount=False`; push only happens in `_activate`. If the overlay has never been activated, `_modal_stack` does not contain it — `pop_modal` no-ops, but the `remove_class("--modal")` removes a class that may not be set. Net effect: when `dismiss_top_modal` chooses some OTHER widget but accidentally routes here (e.g. via aliased subclass `isinstance` match), the call still happens. This is unlikely in normal flow but the path exists.
**Why it bites:** Defensive: low impact, but it papers over a real bug: a `dismiss_overlay()` was dispatched against an overlay that wasn't on the stack. We should log.
**Fix sketch:** Add `_log.debug("InterruptOverlay.dismiss_overlay called with no current payload and not on stack")` when `_current_payload is None AND self not in app._modal_stack`. Functional behavior unchanged; visibility improves.
**Test sketch:** Force-call `dismiss_overlay` with no payload and not on stack; assert no exception.

---

## CMO3-9 [MED] `CompletionOverlay._AutoDismissBubble` posted; routed assist NONE — but `on_completion_overlay__auto_dismiss_bubble` swallows `ev.stop()` exception
**Location:** `input/widget.py:897-902`
**Problem:** The bubble handler calls `ev.stop()` after `_resolve_assist(AssistKind.NONE)`. The bubble message has no `stop()` method by default in some test stubs; the `# type: ignore[attr-defined]` comment confirms the author knows. Production Textual `Message` has `stop()` — so this is fine in prod. But if Textual ever lazily renames or refactors `Message.stop`, this silently raises `AttributeError` and the auto-dismiss bubble is lost. Not a bug today; flag as a fragile attr.
**Why it bites:** Compatibility brittleness; not user-visible until Textual upgrade.
**Fix sketch:** Either drop the `type: ignore` and let mypy enforce, or wrap in `try/except AttributeError: pass`.
**Test sketch:** Stub the bubble message without `stop`; assert handler doesn't raise.

---

## CMO3-10 [MED] `_show_path_completions` defers `assist=OVERLAY` but does NOT cancel a pending stale promotion
**Location:** `input/_path_completion.py:217-233, 262-268`
**Problem:** COMP-AUDIT-M9 introduced `_path_overlay_pending = True` on `_show_path_completions`. If the user types `/file/` then quickly backspaces to `/file` (different completion context — back to path with no trailing slash), `_show_path_completions` is called again, sets `_path_overlay_pending = True`, schedules a new debounce timer. But the previous walker batch may STILL be in flight and arrives at `on_path_search_provider_batch`. The batch's `if message.query != self._current_batch_key: return` guard catches the stale batch by query mismatch — good. But: `_hide_completion_overlay` ALSO sets `_path_overlay_pending = False`. If the user switches from PATH to a SLASH_COMMAND mid-search, `_show_slash_completions` runs `_resolve_assist(AssistKind.OVERLAY)` directly (no defer), then a late path batch arrives, sees `_path_overlay_pending` still True (because `_hide_completion_overlay` wasn't called — assist transitioned via `_resolve_assist` which only hides if `current is OVERLAY`, and current is now also OVERLAY-target so it's idempotent). Result: late path batch could re-promote to OVERLAY when slash overlay is already active.
**Why it bites:** Rare — depends on rapid path→slash context switches. UX symptom: completion list briefly flickers with old path candidates.
**Fix sketch:** Clear `_path_overlay_pending` when context changes from path to non-path. Either in `_show_slash_completions` (head), in `_show_skill_completions`, or — cleaner — in `_resolve_assist(OVERLAY)` itself reset the flag.
**Test sketch:** Trigger path search → before batch arrives, switch to slash → fire stale path batch → assert `_path_overlay_pending` is False and `_resolve_assist` is NOT called again.

---

## CMO3-11 [MED] `_save_to_history` writes file BEFORE updating `_history_idx`; submit→prev arrow shows stale index
**Location:** `input/widget.py:763-786, 788-805`
**Problem:** `action_submit` calls `_save_to_history(text)` which appends to `_history`, then `self._history_idx = -1` runs at line 781. Between those two events, `_save_to_history` runs `os.replace` on the history file (synchronous I/O, can be 10–100 ms on slow disks). During those milliseconds, if `action_history_prev` fires (e.g., key auto-repeat from a held Up arrow), it reads `_history_idx` which is still its pre-submit value, and loads a stale entry instead of stepping into the freshly-appended one.
**Why it bites:** Rare but reproducible with held arrow keys during submit. Surfaces as "I pressed Up right after Enter and got the wrong entry."
**Fix sketch:** Set `self._history_idx = -1` immediately after the in-memory `_history.append(text)` (move it into `_save_to_history` before the disk write), so even if an arrow key fires before disk completes, the index is correct.
**Test sketch:** Patch `os.replace` to sleep; submit; mid-sleep call `action_history_prev`; assert latest entry is loaded.

---

## CMO3-12 [MED] `action_jump_turn_prev_from_composer` doesn't gate on modal-active
**Location:** `input/widget.py:1010-1016`
**Problem:** The Alt+Up / Alt+Down bindings call `self.app.action_jump_turn_prev()` unconditionally. If a modal is on the stack (e.g., HelpOverlay) and Alt+Up reaches HermesInput somehow (e.g., when Help has been focus-restored away), turn-jump triggers underneath the modal — visually confusing.
**Why it bites:** TAUD-7 chose Option A (turn-jump for Alt+Up) but didn't add the modal-active gate. Edge case but real.
**Fix sketch:** Guard with `if self.app.has_focus_capturing_modal(): return` at the start of both actions.
**Test sketch:** With a modal pushed, call the action; assert the output pane's selection didn't change.

---

## CMO3-13 [MED] `CompletionOverlay` is not on the modal stack — `push_modal` collapse hook calls `_resolve_assist(NONE)` and the overlay's auto-close timer still fires
**Location:** `app.py:672-680`, `completion_list.py:288-308`
**Problem:** WID-5 wires `push_modal` to call `inp._resolve_assist(AssistKind.NONE)`, which calls `_hide_completion_overlay()` → `self._set_searching(False)` → `_overlay_commands_only = False` → `_path_overlay_pending = False` — but does NOT cancel `VirtualCompletionList._auto_close_timer`. The list's `watch_searching(False)` does call `_maybe_schedule_auto_close` (which is a no-op when items present), but if a deferred timer was already set, it fires later. The `_fire_auto_dismiss` runs `post_message(self.AutoDismiss())` which bubbles up to `HermesInput.on_completion_overlay__auto_dismiss_bubble` → `_resolve_assist(NONE)` — already NONE, idempotent. So functionally harmless today, but the bubble still propagates and a downstream handler could mis-react.
**Why it bites:** Brittle: any future handler on `_AutoDismissBubble` that doesn't expect to fire while a modal is up will misbehave.
**Fix sketch:** In `_hide_completion_overlay`, also call `clist._cancel_auto_close()` defensively, via `try/except NoMatches`.
**Test sketch:** Schedule the auto-close timer, then push a modal; assert the timer was cancelled (or assert the auto-dismiss bubble does not fire).

---

## CMO3-14 [MED] `_inject_reasoning_command` and `_confirm_model` submit via `inp.action_submit()` without re-syncing `_history_idx`
**Location:** `overlays/config.py:821-847, 919-936`
**Problem:** Both `_confirm_model` and `_inject_reasoning_command` set `inp.value = "/model …"` (or `/reasoning …`) then call `inp.action_submit()`. `action_submit` calls `_save_to_history` (good) and `self._history_idx = -1` (good). But: `inp.value = …` runs through the `value` setter (`load_text(v)`) which fires `on_text_area_changed`, which (because `_history_loading` is False) compares text against `self._history[idx]` — `idx` is whatever it was. If the user had been browsing history (`_history_idx != -1`) when they opened the config overlay, the `value=` write trips the "user edited mid-browse" path at `widget.py:712-715` (sets `_history_idx = -1`) and ALSO `self._draft_stash = None` at line 720. The draft stash the picker tried to preserve via `save_draft_stash()` is wiped immediately after being saved.
**Why it bites:** User's pre-config draft is lost on `/model` or `/reasoning` confirm if they were browsing history when they opened the picker.
**Fix sketch:** Set `inp._history_loading = True` around the `inp.value = …` write, or use `inp.action_submit()` only after restoring history state. Better: have ConfigOverlay store the draft externally rather than rely on HermesInput's stash.
**Test sketch:** Set `_history_idx = 0`, `_draft_stash = "live"`; open config; pick a model; assert `_draft_stash` is preserved (or properly handled).

---

## CMO3-15 [LOW] `_apply_assist` fallback writes `widget.suggestion` directly, bypassing `app.status_ghost_suggestion`
**Location:** `input/_history.py:43-52`
**Problem:** When `_resolve_assist` is missing (unit-fake widgets), `_apply_assist` directly sets `widget.suggestion`. This shim is intended for tests, but production callers can theoretically lose `app.status_ghost_suggestion` sync if a partial mount leaves `_resolve_assist` resolution failing. The risk is minimal because `_resolve_assist` is a class method on `HermesInput`.
**Why it bites:** Only matters for test stubs; not a production issue today. Note for hygiene.
**Fix sketch:** Rename `_apply_assist` → `_apply_assist_for_tests` to flag it as a test-only path.
**Test sketch:** N/A — documentation/naming change.

---

## CMO3-16 [LOW] `SkillPickerOverlay.dismiss()` and `dismiss_overlay()` both call `self.remove()` — duplicate path
**Location:** `overlays/skill_picker.py:317-322, 329, 348`
**Problem:** `SkillPickerOverlay.dismiss()` is `self.remove()`. `ModalOverlayMixin.dismiss_overlay()` is also `self.remove()`. `_dispatch_selected` and `_insert_selected_fragment` call `self.dismiss()` directly; `action_dismiss_picker` calls `self.dismiss_overlay()`. Both paths converge at `on_unmount` (mixin) which pops the stack and restores focus. Today this is fine, but it's a redundant override that violates the "permanent vs ephemeral" mixin contract documented in `_modal_mixin.py:42-46` — `SkillPickerOverlay` is ephemeral, so the default `dismiss_overlay()` is correct and the local `dismiss()` is redundant.
**Why it bites:** Cognitive load + risk that someone adds different logic to one path and not the other.
**Fix sketch:** Delete `dismiss(self)` and have callers use `dismiss_overlay()`. Or rename `dismiss` → `dismiss_overlay` calls only.
**Test sketch:** N/A — refactor.

---

## CMO3-17 [LOW] `_HistoryMixin._show_subcommand_completions` uses `_apply_assist`, bypassing the ILASSIST-1 single-write-site
**Location:** `input/_history.py:330-358`
**Problem:** `_show_subcommand_completions` calls `_apply_assist(self, AssistKind.OVERLAY)` and `_apply_assist(self, AssistKind.NONE)`. `_apply_assist` does delegate to `_resolve_assist` when present (the production case), so this is functionally correct. But the ILASSIST-1 AST sweep audits for direct `self.assist =` writes and indirect `_hide_completion_overlay` calls (per the WID2-2 widened rule). It may NOT audit `_apply_assist` call-sites. So if `_apply_assist`'s shim fallback ever drifts (e.g., gets a non-trivial branch), the AST gate won't catch the violation here.
**Why it bites:** Future maintenance hazard — a "fix" to `_apply_assist` could silently re-introduce a state-machine bypass that the gate misses.
**Fix sketch:** Either remove the `_apply_assist` indirection (call `self._resolve_assist` directly with a `hasattr` guard) or update the ILASSIST-1 gate to also flag direct calls to `_apply_assist` outside `_resolve_assist`.
**Test sketch:** AST gate test asserting `_apply_assist` is only called from inside `_resolve_assist` (or `_HistoryMixin` test-fixture paths).

---

## CMO3-18 [LOW] `ConfigOverlay.show_overlay` swallows `_focus_active_tab` failures via `call_after_refresh`
**Location:** `overlays/config.py:229-233`
**Problem:** `show_overlay` calls `self.call_after_refresh(self._focus_active_tab)`. `_focus_active_tab` queries `OptionList` widgets by id and calls `focus()` — wrapped in `try: ... except NoMatches: pass`. Combined with the `call_after_refresh` delivery, any `RuntimeError: There is no active app` (during tests where app already exited) or DOM mutation between push and refresh causes the focus to silently no-op. The picker opens unfocused; Up/Down/Enter all route to whoever owned focus before.
**Why it bites:** Test/race-only; in normal runs the active app guarantees delivery. Documentation hazard.
**Fix sketch:** Log a warning in `_focus_active_tab` on `NoMatches` instead of silently swallowing.
**Test sketch:** N/A — diagnostic improvement.

---

## CMO3-19 [LOW] `ContextMenu._show_token` race: token bumped only in `show()`, not in `dismiss()`
**Location:** `context_menu.py:222, 307-334`
**Problem:** WID2-8 introduced `_show_token` to invalidate stale `show()` coroutines. The token is bumped in `show()` but NOT in `dismiss_overlay()` or `dismiss()`. Consequence: if a `show()` coroutine is mid-await when `dismiss()` fires, the coroutine post-await checks `_show_token != my_token` — token wasn't bumped, so check passes — and the coroutine resumes, re-adding `--visible` and stealing focus on a menu the user just dismissed.
**Why it bites:** Reproducible when `on_blur` fires during `show()`'s awaits — the menu re-mounts. See CMO3-4 above for the matching higher-severity case.
**Fix sketch:** In `dismiss_overlay()`, prepend `self._show_token += 1` before any state mutation.
**Test sketch:** Patch `mount` to sleep; fire `show()` then `dismiss()`; await; assert menu hidden, no `--visible` class, stack empty.

---

## CMO3-20 [LOW] `InterruptOverlay.on_key` single-char accelerator matches choice-id prefix loosely
**Location:** `overlays/interrupt.py:774-782`
**Problem:** F-2 single-char accelerator does `if event.key == choice.id or event.key == choice.id[:1]:`. If two choices have the same first letter (e.g., "yes", "yolo"), the first one wins. Choice IDs are caller-controlled so this can happen. Worse: `"y"` matches both — first match wins silently.
**Why it bites:** Bound to UX surprise for any caller using ambiguous choice IDs (most callers use `y/n/a/d` style IDs that don't collide).
**Fix sketch:** When multiple choices share a first letter, require full-id match. Or deterministically prefer the choice that exactly matches the full key.
**Test sketch:** Build a payload with choices `["yes", "yolo"]`; fire `key="y"`; assert which choice was selected matches documented precedence.

---

## Coverage note

- Re-read v2 audit WID2-1..21 plus Spec 17 / Spec 11 to anchor survivor scope; confirmed:
  - `MinSizeBackdrop` WID2-1 fix landed correctly (`_push_modal_on_mount=False`, no double-pop).
  - `action_dismiss_autocomplete` WID2-2 now routes through `_resolve_assist`.
  - `HermesInput.can_focus` flipped from `@property` to class attr (WID2-7).
  - `InterruptOverlay.present(replace=…)` synchronous re-push lands (WID2-5).
  - `dismiss_top_modal` exception fallback present (WID2-18) — but with the residual focus-restore gap noted as CMO3-7.
- TAUD-6 ILASSIST-1 invariant: confirmed all direct `self.assist =` writes are inside `_resolve_assist`. `_apply_assist` is the one non-AST-tracked detour (CMO3-17).
- TAUD-5 ghost channel: `update_suggestion()` is called from `on_text_area_changed`; cursor-at-end check (`_cursor_at_end`) is correct. The only gap is the file-drop bypass (CMO3-5).
- Findings concentrate around (a) cross-coroutine modal stack hazards (CMO3-4/19), (b) state-machine race between mid-flight workers and assist transitions (CMO3-2/10/13), (c) keyboard routing edge cases (CMO3-1/12/20), (d) draft/history-state interaction with overlays (CMO3-11/14).
- Files audited but yielded no new findings: `fuzzy.py` (no state machine; pure ranking), `messages.py` (3 message classes, no overlay messages), `pane_manager.py` (out of arbiter scope; no modal lifecycle), `_aliases.py`, `_adapters.py` (mechanical alias registration).
- Counts: 4 HIGH · 10 MED · 6 LOW = **20 findings**.
