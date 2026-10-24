# v4 Composer/overlays audit — survivors after Spec 23

**Counts:** HIGH=4, MED=8, LOW=4

Baseline: v3 (CMO3-1..20) implemented in commit `93f9a7614` on 2026-05-14.
Repo HEAD `cee8d28f8`. Reviewed `hermes_cli/tui/input/*`, `overlays/*`,
`completion_*.py`, `context_menu.py`, `min_size_overlay.py`,
`tooltip.py`, `services/watchers.py`, `services/keys.py`,
`app.py` arbiter slice.

---

## Findings

### CMO4-1 [HIGH] `SkillPickerOverlay._dispatch_selected` loses live draft — CMO3-14 fix not applied symmetrically
**Problem:** `overlays/skill_picker.py:317-333`. CMO3-14 routed `ConfigOverlay._confirm_model` / `_inject_reasoning_command` through `_stash_draft_before_inject` + post-submit `load_text(self._draft_before_inject)`. `SkillPickerOverlay._dispatch_selected` was NOT updated — it still calls `inp.save_draft_stash()` (line 329) then `inp.value = f"${candidate.name}"` (line 331) then `inp.action_submit()` (line 332). `inp.value = …` calls `load_text(v)` which fires `on_text_area_changed`; at `widget.py:736-738` the watcher sees `text != _draft_stash` and sets `_draft_stash = None` — the draft is wiped before submit. After submit, no externalised restore happens.
**Why it bites:** Same UX symptom as CMO3-14 (user's pre-picker draft lost on `$skill` dispatch), only on a different code path. Spec 23 fixed config picker but missed the skill picker.
**Fix sketch:** Mirror the CMO3-14 pattern: capture draft on the picker (e.g. `self._draft_before_dispatch`), set `inp._history_loading = True` around the value write, run submit, then `inp.load_text(self._draft_before_dispatch)` after submit. Or set `inp._history_loading=True` during the value assignment so the on_text_area_changed bail at line 720 short-circuits before nulling the stash.
**Test sketch:** Set `_history_idx == -1`, `inp.text = "draft live"`, open picker, Enter on a candidate; assert `inp.text == "draft live"` after the picker dispatches and clears.

---

### CMO4-2 [HIGH] `_resolve_assist` PICKER rollback calls `update_suggestion()` which re-enters `_resolve_assist` mid-frame
**Problem:** `input/widget.py:401-418`. When `app._open_skill_picker(...)` returns False, the rollback branch (line 410) writes `self.assist = AssistKind.NONE` directly, clears suggestion, then calls `self.update_suggestion()`. `update_suggestion` in `_HistoryMixin` calls `_apply_assist_for_tests` which routes to `widget._resolve_assist(GHOST, suggestion)`. This is a **synchronous re-entry into the same `_resolve_assist` call** before the outer one has returned. The outer flow then falls through to `self.assist = target` at line 422 with `target=AssistKind.PICKER` — overwriting whatever GHOST/NONE state the re-entrant call just set.
**Why it bites:** The visible reactive ends up at `PICKER` even though the rollback `return` should have prevented the line-422 write. Actually look closer: the rollback path has `return` on line 418, so line 422 is skipped — but the re-entrant call has already mutated `self.assist` and `self.suggestion`. Net result: assist=GHOST (potentially), suggestion=ghost text — but the user thinks the picker opened. Worse: `watch_assist` fires for the inner transition, syncing chevron/legend for GHOST, then immediately again for the outer NONE write that happens via the re-entrant path's own internal write. State machine becomes hard to reason about.
**Fix sketch:** Replace `self.update_suggestion()` with a deferred `self.call_after_refresh(self.update_suggestion)` so the outer transaction completes first. Or guard `_resolve_assist` against re-entry with a `_resolving` flag.
**Test sketch:** Mock `_open_skill_picker` to return False; set up history with a ghost match; trigger picker; assert `self.assist == AssistKind.NONE` and the chevron sequence is NORMAL once, not NORMAL→GHOST→NORMAL.

---

### CMO4-3 [HIGH] `_show_skill_completions` filter is case-sensitive but `SkillPickerOverlay._filtered_candidates` is case-insensitive — same `$fragment` shows different sets
**Problem:** `input/_autocomplete.py:159-161` filters skills with `c.name.startswith(fragment)` — case-sensitive. `overlays/skill_picker.py:182-187` uses `q.lower() in c.name.lower() or q.lower() in c.description.lower()` — case-insensitive substring. The inline overlay and the picker disagree about what matches a given fragment.
**Why it bites:** User types `$Test`, inline overlay shows nothing; opens picker (Alt+$) seeded with `Test`, picker shows `$test-thing`. Reproducible inconsistency between two surfaces that present the same dataset under the same trigger.
**Fix sketch:** Pick one convention (lower-case prefix or lower-case substring) and apply to both. Recommend `c.name.lower().startswith(fragment.lower())` in `_show_skill_completions` to match `c.startswith("/"+fragment)` in `_show_slash_completions` casing-wise — or normalise both via `casefold()`.
**Test sketch:** Build candidate `SkillCandidate(name="test-skill", enabled=True)`; assert both `_show_skill_completions("Te")` and `SkillPickerOverlay(seed_filter="Te")._filtered_candidates()` return it.

---

### CMO4-4 [HIGH] Modal-stack default `_focus_caller: Widget | None = None` is a class attribute shared across all `ModalOverlayMixin` users
**Problem:** `overlays/_modal_mixin.py:52`. `_focus_caller: Widget | None = None` is declared at class scope, not in `__init__`. It becomes per-instance only after the first `_capture_focus_caller()` write. Until then, reads see the class attribute. With multiple overlays in the codebase (Help, Usage, Commands, Workspace, SessionOverlay, ConfigOverlay, InterruptOverlay, ContextMenu, SkillPickerOverlay, ToolPanelHelpOverlay, …) sharing the mixin, a stale `_focus_caller` set on one class (via assignment to `cls._focus_caller`) would leak to all others. Today no code writes the class attribute, so the bug is latent — but `_restore_focus_to` reads `self._focus_caller` and tests/fixtures sometimes shortcut by patching the class.
**Why it bites:** Latent footgun. The same pattern was called out in MEMORY (`feedback_module_split_mutable_globals`, `feedback_widget_property_leakage`); the canonical fix is to initialise in `__init__`.
**Fix sketch:** Add `__init__` to `ModalOverlayMixin` that calls `super().__init__(*args, **kwargs)` and sets `self._focus_caller = None`. Or document and remove the class default so a missing instance write raises `AttributeError` loudly.
**Test sketch:** Patch `ModalOverlayMixin._focus_caller` to a sentinel; instantiate two overlays; assert each has its own `_focus_caller is None`, not the sentinel.

---

### CMO4-5 [MED] `_open_skill_picker` idempotent-reuse path skips top-of-stack guard if a SkillPicker is BELOW a focus-capturing modal
**Problem:** `app.py:772-787`. The CMO3-1 loop iterates `_modal_stack` reversed, skipping `_NON_BLOCKING` entries. If it hits a `SkillPickerOverlay` first, it `break`s and falls through to `set_filter` — but only if the picker is the topmost non-backdrop entry. Correct. **However**, if the order is `[SkillPicker, ConfigOverlay]`, the reversed iteration sees `ConfigOverlay` first → not in _NON_BLOCKING → not SkillPicker → return False. Good. If order is `[ConfigOverlay, SkillPicker]` (picker pushed on top), reversed iteration sees SkillPicker first → break → falls through to `query(SkillPickerOverlay)` → `set_filter`. The picker reuses the existing mount but the ConfigOverlay is still beneath it on the stack — pressing Esc on the picker dismisses it, then the focus restores to the ConfigOverlay's focus_caller (HermesInput from before config opened). Stack discipline says it should restore to ConfigOverlay. Net: picker close path mis-handles the predecessor.
**Why it bites:** Mostly theoretical because no UX flow currently puts SkillPicker on top of ConfigOverlay, but if `Alt+$` is allowed while config is open (no guard prevents it), the user sees the config disappear behind on Esc.
**Fix sketch:** In `_open_skill_picker`, when iterating reversed and finding SkillPicker, also assert nothing focus-capturing sits BELOW it before allowing reuse. Or block `Alt+$` when `has_focus_capturing_modal()` and top isn't already a SkillPicker.
**Test sketch:** Push ConfigOverlay then SkillPicker; `_open_skill_picker(seed="")` → assert returns False (current returns True).

---

### CMO4-6 [MED] `ContextMenu.show` second `--modal` re-add after dismiss-race leaves `--modal` set but stack empty
**Problem:** `context_menu.py:208-298`. CMO3-4 added the post-await guard at line 288 (`if "--modal" not in self.classes: return`). But the converse race exists: synchronous `pop_modal(self)` + `push_modal(self)` happen at lines 248-255 *before* the awaits. If a concurrent `dismiss_overlay()` fires AFTER push but BEFORE the first await (e.g. via on_blur from focus loss during the `_capture_focus_caller` of another widget that's also async), `dismiss_overlay` removes `--modal` and pops the stack. The `show()` coroutine then awaits child removal/mount, hits the `--modal not in classes` guard, and returns — but `add_class("--modal")` was already done line 256, then dismiss removed it on line 330. The stack pop happened. So the guard catches it. **However:** the `_show_token` bump in `dismiss_overlay()` (line 321) happens, but `show()` does NOT compare `_show_token` against `my_token` at the `--modal` check on line 288 — it only checks token at lines 264 and 284. So the `--modal` guard correctly catches this case, but the architecture is fragile: any future addition between `--modal` re-add and the next token check could bypass.
**Why it bites:** Defensive — the current code is correct, but the layering of two parallel invariants (`_show_token` and `--modal` class) means a refactor that removes one without the other reintroduces CMO3-4.
**Fix sketch:** Consolidate on `_show_token` alone — after each await, check `if self._show_token != my_token: return`. The `--modal` class is a CSS concern, not a flow-control concern.
**Test sketch:** Patch `mount` to sleep; fire `show()` then `dismiss_overlay()` from `on_blur`; await; assert menu hidden, stack empty, no `--modal` class.

---

### CMO4-7 [MED] `_resolve_assist` PICKER→NONE rollback skips the standard NONE teardown (status_ghost_suggestion not propagated through `_apply_assist_for_tests`)
**Problem:** `input/widget.py:401-418`. When picker mount fails, the code path is: clear suggestion → set `self.assist = AssistKind.NONE` direct write → clear suggestion again (defensive) → set `app.status_ghost_suggestion = False` → `update_suggestion()`. Compare to the NONE branch above (lines 366-372) which does the same but THEN falls through to `self.assist = target` at line 422 — so `watch_assist` fires once. The rollback branch sets `self.assist = AssistKind.NONE` THEN returns. `watch_assist` fires for NONE. Then `update_suggestion` may call `_resolve_assist(GHOST)` synchronously (see CMO4-2), which writes `self.assist = GHOST`. Two fires in rapid succession; chevron/legend ping-pongs.
**Why it bites:** Visible glitch (chevron flicker) when picker mount fails and there's a history match. Coupled to CMO4-2 but separate root cause: the rollback duplicates state machine work.
**Fix sketch:** After the rollback `return` at line 418, the function should bottom-out via the same path as a normal NONE target. Move the entire rollback into `_resolve_assist(NONE)` recursion (with a re-entry guard), or factor `_resolve_assist_to_none()` and call it.
**Test sketch:** With history match, fail picker mount; assert exactly one `watch_assist` fire with `new=NONE`, not a NONE→GHOST sequence.

---

### CMO4-8 [MED] `_save_to_history` resets `_history_idx = -1` BEFORE disk write but AFTER `_history.append` — race window narrower but still present
**Problem:** `input/_history.py:107-108`. CMO3-11 moved the `_history_idx = -1` reset from `action_submit` into `_save_to_history`. But the order is `_history.append(text)` (L107) then `self._history_idx = -1` (L108) then `os.replace(...)` (L121, ~10ms typical). A held Up-arrow keystroke arriving between L107 and L108 reads `_history_idx` still at its pre-append value (e.g. 5) but `_history` now has one more entry, so `action_history_prev` decrements 5→4 and loads `_history[4]` — which used to be index 4 but is now offset by one due to the append. The user sees the wrong entry.
**Why it bites:** Less reproducible than the original CMO3-11 (the disk-write window is gone), but the in-memory append window still exists. Held Up after Enter shows an off-by-one entry.
**Fix sketch:** Set `_history_idx = -1` BEFORE `_history.append(text)` to make the index consistent with whichever snapshot the reader sees.
**Test sketch:** Mock `_history.append` to call `action_history_prev` between insertion and return; assert latest entry is loaded, not the prior one.

---

### CMO4-9 [MED] `dispatch_input_submitted` `_is_known_slash_command` rejects multi-word commands even when subcommand list is empty for the parent
**Problem:** `services/keys.py:22-43`. `subs = getattr(inp, "_slash_subcommands", {}).get(cmd, [])` — if `cmd` has no entry in the dict, returns `[]`. The check `if subs and len(parts) > 1` short-circuits (subs is empty), so it passes. But if subs is **defined as `[]`** explicitly (registry contains the key with empty list), same behaviour: subs is falsy. Net: a command that registers `_slash_subcommands["/foo"] = []` and is invoked as `/foo bar` passes validation, calling `/foo` with the bogus "bar" arg. The validator is permissive when subs is empty.
**Why it bites:** Slash commands that don't take any subcommands silently accept arbitrary args at validation. Downstream handlers must filter the args themselves. Inconsistent with the intent of the validator (which is to be a strict frontend gate).
**Fix sketch:** Distinguish "no subcommand registry entry" (= free-form args allowed) from "registry entry exists but empty" (= no args allowed). Use `subs = inp._slash_subcommands.get(cmd, NOT_REGISTERED)` and only enforce when `subs is not NOT_REGISTERED`.
**Test sketch:** Register `inp._slash_subcommands = {"/foo": []}`; submit `/foo bar`; assert hint flashed: `Unknown subcommand: bar`.

---

### CMO4-10 [MED] `CompletionOverlay._AutoDismissBubble` is posted by `on_virtual_completion_list_auto_dismiss` even when a focus-capturing modal is now on the stack
**Problem:** `completion_overlay.py:197-202`. The auto-dismiss path: list's timer fires `AutoDismiss` → CompletionOverlay handler clears highlighted_candidate and posts `_AutoDismissBubble`. CMO3-13 added defensive cancel in `_hide_completion_overlay`, but the AutoDismiss is fired directly from the VirtualCompletionList (`_fire_auto_dismiss` at completion_list.py:305-308) — its `is_mounted` check guards only that the list itself is alive. If a modal was pushed after the timer was scheduled but before it fired (so `_hide_completion_overlay` didn't get called — the path via `push_modal` collapse hook at app.py:677-684 calls `inp._resolve_assist(AssistKind.NONE)` which DOES call `_hide_completion_overlay`, cancelling the timer — good). But the cancel happens on the HermesInput, not the list directly: `_hide_completion_overlay` queries the list and calls `_cancel_auto_close`. If the list query raises NoMatches (e.g. screen mid-teardown), the cancel is skipped silently; the bubble can still post under a modal.
**Why it bites:** Edge case (NoMatches on the list during a modal push), but the path of "AutoDismiss bubble posts after modal opens" remains possible.
**Fix sketch:** Add an `app.has_focus_capturing_modal()` early-return guard in `on_virtual_completion_list_auto_dismiss` before reposting the bubble. Or have `CompletionOverlay._AutoDismissBubble.bubble = True` consumer (`on_completion_overlay__auto_dismiss_bubble` at widget.py:917) check `has_focus_capturing_modal()` and bail.
**Test sketch:** Schedule auto-close; push InterruptOverlay; fire timer manually; assert bubble doesn't propagate to widget OR widget's handler no-ops.

---

### CMO4-11 [MED] `InterruptOverlay._activate` pushes modal AFTER `_render_current` — exception in renderer leaves overlay visible but off the stack
**Problem:** `overlays/interrupt.py:393-422`. Order: add `--visible`, set urgency class, `current_kind = payload.kind`, `_render_current()` (line 413), `_capture_focus_caller()`, `push_modal(self)` (line 419). If `_render_current` raises (variant-specific renderer fails, e.g. malformed payload), the overlay is `--visible` and `display=True` but never pushed onto `_modal_stack`. Esc routed via `dismiss_top_modal` finds it absent from the stack and doesn't dispatch; the user sees a visible overlay they can't dismiss with Esc (must use F2/etc.).
**Why it bites:** A rendering failure (e.g. malformed diff_text for APPROVAL) makes the overlay un-dismissable via the canonical Esc path. Mitigated by the variant renderers' try/except wrappers, but `_render_clarify` and `_render_undo` have no outer try.
**Fix sketch:** Move `push_modal(self)` BEFORE `_render_current()`. Even if rendering fails, the stack is consistent and Esc dismisses. Pair with a try/except around `_render_current` that calls `_teardown_current` on failure.
**Test sketch:** Patch `_render_clarify` to raise; call `_activate(clarify_payload)`; assert `self in app._modal_stack` and `dismiss_top_modal()` succeeds.

---

### CMO4-12 [MED] `watch_items` highlight-preservation matches on `(display, insert_text)` — SlashCandidate has no `insert_text`, falls back to `getattr(..., "")` collision
**Problem:** `completion_list.py:354-360`. The CMO3-2 highlight-preservation uses `getattr(c, "insert_text", "")` for both old and new. For `SlashCandidate` (no `insert_text` attr), both sides return `""`, so the match collapses to `display` equality. Multiple commands with the same `display` (e.g. aliases registered twice) collide; the FIRST match wins. The intended invariant (preserve the user's exact selected candidate) breaks when the rerank reorders aliases.
**Why it bites:** Subtle — aliases with identical display strings appear stable but actually preserve the WRONG one if the original was the 2nd alias and the rerank put a different alias of the same display first.
**Fix sketch:** Match on `(type(c), c.display, getattr(c, "command", None), getattr(c, "insert_text", None))` so SlashCandidate matches on `command`, PathCandidate on `insert_text`. Or `id(prev)` if the same object is preserved across batches (it's not, since batches are freshly built).
**Test sketch:** Build two SlashCandidates with same `display="X"` and different `command="/x1"`, `/x2"`; highlight index 1 (`/x2`); push batch with reversed order; assert highlighted points to `/x2` not `/x1`.

---

### CMO4-13 [LOW] `ContextMenu.on_blur` calls `dismiss()` which calls `dismiss_overlay()` — token bumped in `dismiss_overlay` but `dismiss()` is also called by item-action paths
**Problem:** `context_menu.py:342-348`. `dismiss()` is a thin alias for `dismiss_overlay()`. `_ContextItem.on_click` (line 91) calls `self.app.query_one(ContextMenu).dismiss()` after running the item action. The dismiss bumps `_show_token`, which is correct — but if `show()` is in flight when an item is clicked (rare; click typically waits for menu fully shown), the token mismatch triggers the abort guards. This is correct behaviour, just brittle: any future call site that uses `dismiss()` (the alias) without realising it now invalidates pending shows could surprise.
**Why it bites:** Maintenance hazard. The alias-to-dismiss-overlay relation is documented but easy to miss.
**Fix sketch:** Delete `dismiss()` alias; have callers use `dismiss_overlay()`. Or document the side effect inline.
**Test sketch:** N/A — refactor.

---

### CMO4-14 [LOW] `_AutocompleteMixin.action_accept_autocomplete` writes `self.value = new_value` which routes through `load_text`, firing `on_text_area_changed` and nuking `_draft_stash`
**Problem:** `input/_autocomplete.py:264-266`. `self.value = new_value` calls `load_text(new_value)` (widget.py:454-456), which fires `on_text_area_changed`. At widget.py:736-738, if `text != _draft_stash`, the stash is invalidated. Accepting a completion always changes text, so any draft stash is wiped at the moment of accept. The user had pressed Up to browse history (saving the live draft), then typed Tab to accept a completion that fuzzy-ranked against the history entry — the live draft they expected to return to is now lost.
**Why it bites:** Subtle but reproducible. Accept-completion-while-browsing is an unusual flow but plausible.
**Fix sketch:** Set `inp._history_loading = True` around the `self.value = new_value` write so on_text_area_changed bails at the top.
**Test sketch:** Set `_draft_stash = "live"`, `_history_idx = 0`, accept completion; assert `_draft_stash == "live"`.

---

### CMO4-15 [LOW] `TooltipMixin._ensure_tooltip_state` initialises via `self.__dict__` check — survives Spec 25 (HYG3) per-instance fix, but doesn't chain `super().__init__`
**Problem:** `tooltip.py:53-58`. HYG3 fixed the shared-class-attr issue by switching to `self.__dict__` lazy init (good). But the mixin still has no `__init__`, relying on `_ensure_tooltip_state` being called from each touch point. If a subclass overrides `on_mouse_enter` without calling super and skips `_ensure_tooltip_state`, the first `_show_tooltip` may run with no state (raises AttributeError, swallowed by the outer except at line 108). Defensive.
**Why it bites:** Future-subclass hazard. Documentation drift risk.
**Fix sketch:** Add `def __init__(self, *args, **kwargs): super().__init__(*args, **kwargs); self._tooltip_timer = None; self._tooltip_widget = None`. Removes the need for `_ensure_tooltip_state`'s `__dict__` check.
**Test sketch:** N/A — refactor.

---

### CMO4-16 [LOW] `composer-concept.md` doesn't document Spec 23's `_path_overlay_pending` clear on OVERLAY transition (CMO3-10)
**Problem:** `widget.py:388-392` adds `_path_overlay_pending = False` reset inside the OVERLAY-target branch of `_resolve_assist`. This is the CMO3-10 fix but is not reflected in `docs/composer-concept.md` which TAUD-16 maintains. The 3-axis frame description still says "pending state cleared by `_hide_completion_overlay`" — incomplete.
**Why it bites:** Doc drift; future reviewers re-investigating "why pending=False here" lose context.
**Fix sketch:** Add a sentence in composer-concept.md §17 (or wherever pending is documented) noting "promotion-on-target-OVERLAY also clears the flag (CMO3-10)".
**Test sketch:** N/A — doc only.

---

## Coverage note

- All 20 v3 CMO3-* findings were checked for completeness; CMO3-14 was fixed in `ConfigOverlay` but not symmetrically in `SkillPickerOverlay` → surfaced as CMO4-1 (HIGH).
- Re-entry hazard in `_resolve_assist` (CMO4-2/CMO4-7) is a new pattern not in v3 — surfaced by reading the rollback branch carefully.
- Case-sensitivity drift between inline completions and picker (CMO4-3) is a new finding.
- Mutable class-attr hazard on `_focus_caller` (CMO4-4) mirrors the well-documented MEMORY pattern but in a place that wasn't audited before.
- Stack ordering / push-after-render bug in InterruptOverlay (CMO4-11) is new.
- All "permanent overlay" pop/push contracts (ConfigOverlay, ReferenceModal, SessionOverlay, ToolPanelHelpOverlay, ContextMenu, InterruptOverlay) audited; pop/push symmetry holds — except for the push-after-render exception path noted in CMO4-11.
- `MinSizeBackdrop` discipline (`_push_modal_on_mount=False`, no auto-pop) confirmed correct.
- Focus-restore fallback chain (`_focus_caller` → `HermesInput` → `None`) in `_modal_mixin.py` confirmed correct except for the class-attr default (CMO4-4).
- Counts: **4 HIGH · 8 MED · 4 LOW = 16 findings**.
