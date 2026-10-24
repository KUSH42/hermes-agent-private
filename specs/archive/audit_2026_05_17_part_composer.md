# Composer / Input Audit — 2026-05-17

**Scope:** `hermes_cli/tui/input/`, `_composer_shared.py`, `completion_*.py`, `path_search.py`, `fuzzy.py`, `widgets/input_legend_bar.py`, `widgets/image_bar.py`, `widgets/inline_media.py`, `services/clipboard.py`, `input_widget.py`.

**Concept doc:** `docs/composer-concept.md` v1.4 (APPROVED 2026-05-16).

Findings are grouped by sub-area. Severities: **HIGH** = breaks documented contract or user-observable defect; **MED** = inconsistency/race/latent bug; **LOW** = nit/cosmetic.

---

## MODE / Rev-search

### [HIGH] [CMP-1] Rev-search query never refines as the user types
**File:** `hermes_cli/tui/input/_history.py:215-267`, `widget.py:810-874`
**Concept clause (composer-concept §MODE table):** `REV_SEARCH | text after Ctrl+R cycles via _rev_query` (placeholder `reverse-i-search: <query>_`).
**Problem:** `self._rev_query` is written exactly once on entry (`_history.py:222 self._rev_query = current`) and cleared on exit (`_history.py:279`). No write site refines it as the user types. `on_text_area_changed` (`widget.py:810`) updates `self.text` and dispatches autocomplete but never propagates a change into `_rev_query`. So pressing letters during rev-search does not narrow the query; the placeholder counter (`_rev_total_matches`) and the find loop (`_rev_search_find` uses `self._rev_query` as default) keep using the entry-time value. Effective behaviour: rev-search is "Ctrl+R then arrow keys"; typing characters loads them into the textarea but `_rev_query` stays empty (or stays at whatever `current` was at entry). This contradicts the §MODE row's `_rev_query` reactive description and the §12 v1.4 changelog entry which closed "rev-search placeholder is set once" as already implemented — the placeholder *refreshes*, but its source value never changes.
**Fix:** in `on_text_area_changed`, when `self._rev_mode and not self._history_loading`, mirror `self.text` (or `self.text` minus the loaded match prefix) into `self._rev_query` and re-run `_rev_search_find()` from `_rev_idx` to refine. Alternatively, keep `_rev_query` orthogonal to `self.text` and route key events directly into `_rev_query` while suppressing text insertion in rev mode.

### [HIGH] [CMP-2] Rev-search no-match exit silently leaves draft text
**File:** `hermes_cli/tui/input/_history.py:215-267`
**Concept clause (§drift #15 v1.5):** "leak — entering rev-search and exiting without typing or matching any entry leaves the stale stash... CLOSED v1.5".
**Problem:** When the initial query has no match, `action_rev_search` falls through the `while idx >= 0` loop without calling `_exit_rev_mode`. The widget stays in `_rev_mode=True` with `_rev_saved_value` set to the user's pre-Ctrl+R text, but the textarea still shows that text and the chevron has flipped to `⟲`. If the user then presses Ctrl+G, `_exit_rev_mode(accept=False)` runs and reloads `_rev_saved_value` — that case works. But if the user types or presses Enter, `on_text_area_changed` does not exit rev mode (CMP-1) and `action_submit` calls `_exit_rev_mode(accept=True)` which discards `_rev_saved_value` and submits whatever is in the textarea (the entry-time draft). Conversely, the `accept=True` branch then sets `_history_idx = match_idx` based on stale `_rev_match_idx = -1`, which falls into the `0 <= match_idx < len(hist)` False branch and resets to -1 — fine, but the user has unintentionally committed their draft as a "matched" rev-search entry. The "no-match silent acceptance" path is not behaviorally distinguished from a real match.
**Fix:** when `action_rev_search` exits the `while` loop without a hit, either keep the chevron neutral until first refinement, or fire `app.feedback.flash("no rev-search match")` and stay in rev mode showing the unchanged draft, or exit rev mode immediately with `accept=False`. Today the no-match path is invisible to the user.

### [MED] [CMP-3] Bash chevron switch can lose the bash hint if user toggles fast
**File:** `widget.py:1068-1082`, `widget.py:810-874`
**Problem:** `_sync_bash_mode_ui` is called from `on_text_area_changed` whenever `--bash-mode` class flips. It sets `_bash_hint_shown = True` on first entry; on exit it issues `feedback.cancel(...)`. There is no path to re-arm `_bash_hint_shown` after exit, so the second time the user types `!` in the same session no hint is shown. The §LOW class would be fine if this were intentional (one-shot), but the docstring on the helper does not say "one-shot per session". Bigger issue: backspace-at-col-1 exit (`widget.py:678-685`) calls `load_text(self.text[1:])` which triggers `on_text_area_changed` recursively before `_handling_file_drop` is set — fine, but the exit fires `feedback.cancel`, then the next `!` keystroke does **not** re-show the hint because `_bash_hint_shown` is sticky. This conflicts with the §Drift #9 v1.4 wording that says CMP-11 "added a first-entry hint" — *first entry per session*, not first entry per cycle. Need an explicit reset in `_sync_bash_mode_ui` (or never reset and document as one-shot in the concept doc).
**Fix:** reset `self._bash_hint_shown = False` inside the `if not is_bash` branch of `_sync_bash_mode_ui`, OR document the one-per-session intent in §drift §9.

### [MED] [CMP-4] LOCKED still allows `Enter` to submit via `action_submit`
**File:** `widget.py:610-640`, `widget.py:878-902`
**Concept clause (§MODE table LOCKED row):** "service-side caller sets `self.disabled = True` ... composer locked".
**Problem:** `_on_key` handles Enter by calling `action_submit()` unconditionally (after the `if event.is_printable and self.disabled: prevent_default` early return). Enter is not flagged `is_printable` so it bypasses that guard. `action_submit` early-returns when `self.disabled or not text`, so the submit is dropped — but the message `Submitted` is never posted, no flash is fired, and the user sees nothing. This is silent-drop behaviour for an obvious user intent (pressing Enter while locked).
**Fix:** in `action_submit`, when `self.disabled and text`, fire `app._flash_hint("input locked — agent is busy", level="warn", 1.5)` so the user gets visible feedback that their Enter was discarded.

### [LOW] [CMP-5] `watch_assist` always calls `_refresh_placeholder` and `_compute_mode` — including for NONE↔GHOST
**File:** `widget.py:979-988`
**Problem:** Every ASSIST transition (including the very common NONE↔GHOST sweep on each keystroke) triggers `_refresh_placeholder()` + `_compute_mode()`. `_refresh_placeholder` does DOM/`app.size` reads inside try; `_compute_mode` reads `has_class()`. Cost is small but it's repeated on every keystroke that toggles ghost. The picker chevron/legend sync is already gated on `new == PICKER or old == PICKER`; the placeholder refresh is not.
**Fix:** gate `_refresh_placeholder()` to only fire when `new` is PICKER, OVERLAY, or NONE-from-PICKER/OVERLAY — i.e. when the placeholder text could actually differ. GHOST never changes the placeholder, so it's pure overhead.

---

## ASSIST / Completion overlay

### [HIGH] [CMP-6] `_resolve_assist` GHOST→GHOST short-circuit doesn't update `_ghost_legend_shown` first-paint
**File:** `widget.py:405-418`, `_history.py:23-32, 460-462`
**Problem:** `_resolve_assist(GHOST, "...")` early-returns inside the `if current == target` branch, only mutating `self.suggestion`. The watcher `watch_assist` therefore does NOT fire, so the chain `_apply_assist → _resolve_assist → (no transition) → _show_ghost_legend` is unwired for the GHOST→GHOST case. `_show_ghost_legend` is still called by `update_suggestion` (the caller side), so the legend will eventually flash. But if `update_suggestion` is bypassed (e.g. the early-return path in `_resolve_assist_to_none → call_after_refresh(update_suggestion)`), the legend may render stale state.
**Fix:** make GHOST→GHOST early-return idempotent w.r.t. legend by calling `_show_ghost_legend(self)` inside the short-circuit before returning. Tighter: stop coupling legend to a per-call helper; move it to a dedicated `watch_suggestion` watcher.

### [HIGH] [CMP-7] `_show_path_completions` clears the list before the debounce fires, losing the in-flight items
**File:** `input/_path_completion.py:236-252`
**Problem:** Order is: (1) cancel debounce timer, (2) bump search token, (3) `_set_searching(True)`, (4) `_push_to_list([])` — *clears the visible items immediately*, (5) set `_path_overlay_pending=True`, (6) schedule the 120 ms debounce. So whenever the user types another `@`-fragment character, the previous candidate list is wiped to empty for 120 ms before the new walk even starts. Combined with `_completion_overlay_active_for_navigation()` returning `False` during the pending window (CMO3-10a), Up/Down route to history nav for ~170 ms after every keystroke. The "shimmer FIRST" comment is misleading — `_push_to_list([])` triggers `watch_items(old=non-empty, new=())` which sets `highlighted=-1` and posts `_update_overflow_badge`. The highlight preservation logic in `watch_items` (CMO4-12) is therefore useless in this code path because `old → ()` clears the prior selection on every keystroke.
**Fix:** don't `_push_to_list([])` synchronously on every keystroke. Keep the previous candidates visible (greyed out via the shimmer overlay) until the new batch's first arrival, then `_push_to_list(ranked)` swaps them. Alternatively, only clear when the new fragment is structurally different (different parent dir) — same-dir refinement should re-rank in place.

### [MED] [CMP-8] `_path_overlay_pending` is cleared on overlay supersession but not on REV_SEARCH / LOCKED transitions
**File:** `widget.py:441-454, 873`; `_path_completion.py:96-97`
**Problem:** `_path_overlay_pending` is cleared by (a) `_hide_completion_overlay`, (b) `_resolve_assist(OVERLAY)` supersession, and (c) `_resolve_assist(PICKER)` rollback (CO-4). It is NOT cleared when the composer enters LOCKED (`_set_input_locked(True)` doesn't touch it) or REV_SEARCH (`action_rev_search` calls `_apply_assist(NONE)` which goes through `_resolve_assist(NONE)` → `_hide_completion_overlay` — OK, that path does clear). Lock path: `_set_input_locked(True)` sets `self.disabled = True` and recomputes mode, but does not call `_resolve_assist(NONE)`. So if a path search was pending when streaming starts, the batch arriving during LOCKED will hit the `if getattr(self, "_path_overlay_pending", False)` branch in `on_path_search_provider_batch` and call `_resolve_assist(OVERLAY)` — opening the overlay while the input is supposed to be locked. The locked-mode chevron then fights with the COMPLETION chevron.
**Fix:** in `_set_input_locked(True)`, call `self._resolve_assist(AssistKind.NONE)` before flipping `disabled`. This forces the pending path-batch promotion to drop on the path_search_token bump that `_resolve_assist(NONE) → _hide_completion_overlay` already performs.

### [MED] [CMP-9] PICKER rollback's `call_after_refresh(update_suggestion)` can run after a subsequent state change
**File:** `widget.py:478-484`
**Problem:** When `_open_skill_picker` returns False, the rollback path schedules `self.call_after_refresh(self.update_suggestion)` to re-arm ghost. If the user immediately types `/` (entering SLASH overlay) or `!` (entering BASH), the deferred `update_suggestion` runs after the new state is established. `update_suggestion` checks `self.assist in (OVERLAY, PICKER)` and early-returns for OVERLAY — good. For BASH, no guard; ghost will be offered in BASH mode against history that includes shell commands. Concept §KIND-axis-gates says "In BASH: PATH kinds remain eligible" but ghost text is not listed; the §ASSIST GHOST eligibility table doesn't mention BASH at all. Drift: ghost-in-bash is unspecified.
**Fix:** in `update_suggestion`, early-return when `self.has_class("--bash-mode")` (or document explicitly that ghost is intentionally allowed in BASH). Pick one.

### [MED] [CMP-10] `on_completion_overlay__auto_dismiss_bubble` accesses `app.has_focus_capturing_modal()` without `getattr`
**File:** `widget.py:1015-1031`
**Problem:** `self.app.has_focus_capturing_modal()` is wrapped in try/except, but the exception comment says "app pre-mount; fall through to normal handling". The fall-through then calls `self._resolve_assist(AssistKind.NONE)` which itself accesses `self.app.status_ghost_suggestion` — same pre-mount risk. The bubble is handled, but the rationale is muddled: if the app is pre-mount we cannot know whether a modal is present, and the safer default is to swallow the bubble (no `_resolve_assist`) rather than tear down state when we cannot probe modal context.
**Fix:** if `has_focus_capturing_modal` raises, return early (drop the bubble) instead of falling through to teardown.

### [MED] [CMP-11] `_show_path_completions` does not gate on LOCKED / REV_SEARCH
**File:** `input/_path_completion.py:236-252`; called from `_autocomplete.py:83-88`
**Problem:** `_update_autocomplete` does not gate by mode before dispatching path completion. Concept §KIND-axis-gates says "In REV_SEARCH and LOCKED: `_update_autocomplete` early-returns". Code: there is no such early-return. The actual gate is indirect: REV_SEARCH wraps text load in `_history_loading` which only suppresses the stash-invalidation block (lines 818-826), not the autocomplete dispatch path (line 872 `self._update_autocomplete()`). LOCKED is gated by the `is_printable + disabled` guard at the top of `_on_key` (so keystrokes don't reach the textarea), but `on_text_area_changed` fires from any text mutation (load_text), which can come from `_history_load` etc. So the doc and the code disagree: the concept says `_update_autocomplete` early-returns under REV_SEARCH/LOCKED, but it doesn't.
**Fix:** add `if self._rev_mode or self.disabled: return` at the top of `_update_autocomplete` to match the concept. Or, update the concept to remove the false gate.

### [LOW] [CMP-12] `_show_subcommand_completions` uses `startswith(norm_frag)` instead of fuzzy_rank
**File:** `_history.py:385-416`
**Problem:** Slash and skill completions go through `fuzzy_rank`; subcommand completions filter with bare `startswith()` and never sort by score. Behaviour drift: typing `/co commit` ranks the parent fuzzy but the subcommand list is strictly prefix-matched. Concept §KIND table says SLASH_SUBCOMMAND uses "per-command subcommand list" without specifying fuzzy vs prefix — but the inconsistency with sibling slash completion is user-visible.
**Fix:** route subcommand candidates through `fuzzy_rank` for parity with slash/skill, or document the prefix-only behaviour explicitly in the concept.

---

## KIND / Detection

### [MED] [CMP-13] `_SLASH_FULL_RE` early branch in `_update_autocomplete` duplicates `detect_context`'s `_SLASH_RE`
**File:** `input/_autocomplete.py:46-65`; `completion_context.py:54`
**Problem:** There are now two pattern matchers for `/cmd` — the early-branch matcher in `_update_autocomplete` (uses `_SLASH_FULL_RE`) and `detect_context` (uses `_SLASH_RE`). Both are `^/([\w-]*)$`. The early branch has an extra `'\n' not in value` guard which `detect_context` lacks (a multi-line `/cmd\nfoo` would still match `_SLASH_RE` because regex uses default re.match on the head). Concept §KIND SLASH row mentions the early branch and `'\n' not in value` guard but treats the duplication as a structural feature. Risk: future regex edits will diverge.
**Fix:** delete `_SLASH_FULL_RE` from `_constants.py` and let the early branch call `detect_context` with a fast-path return. Or, document `_SLASH_FULL_RE` as a deliberate copy with a `# keep in sync with completion_context._SLASH_RE` comment.

### [MED] [CMP-14] `_ABS_PATH_RE` triggers ABSOLUTE_PATH_REF for "/foo" after whitespace, but also for the slash command argument case
**File:** `completion_context.py:63, 124-132`
**Problem:** `_ABS_PATH_RE` matches `/abs/path` after whitespace, and the dispatcher checks `not head.startswith(full_path) and not _SLASH_CMD_INVOCATION_RE.match(head)` to avoid triggering inside `/cmd /tui`. But `_SLASH_CMD_INVOCATION_RE = r"^/[\w-]+\s"` only matches when there's whitespace after the command — so `/cmd/foo` (no space) does not match, and `_ABS_PATH_RE` will trigger for a path-looking suffix. The user's intent of typing `/cmd/foo` as a single slash command is ambiguous; the regex prefers ABSOLUTE_PATH_REF for that case. This is probably wrong: `/cmd` matches `_SLASH_RE` first since `^/([\w-]*)$` requires the whole head — `/cmd/foo` has a `/` inside so does not match. `_SLASH_SUBCMD_RE` requires a space. So `/cmd/foo` falls to `_ABS_PATH_RE`. Concept doesn't enumerate this corner. Likely benign because no shipped slash command has `/` in its argument, but it is an unexpected KIND classification.
**Fix:** widen `_SLASH_CMD_INVOCATION_RE` to also match `/cmd/` (allow `/` after command) OR document the precedence so future commands like `/skill/run` are not silently routed to path search.

### [LOW] [CMP-15] `CompletionContext.NONE` is the sentinel but `detect_context` never returns it
**File:** `completion_context.py:33-41, 136`
**Problem:** `NONE = 0` is the documented initial sentinel ("first keystroke replaces it"). `detect_context` returns `NATURAL` for non-matching input. So `NONE` only ever appears via the `__init__` placeholder. Code paths that test `if context is NONE` (e.g. would-be guards) are silently dead. Worth a `# only ever the __init__ sentinel; detect_context returns NATURAL` comment so future maintainers don't add NONE branches.
**Fix:** add a comment near the `NONE = 0` line documenting the sentinel-only usage; or collapse `NONE` and `NATURAL` if no code distinguishes them. (Tests may depend on the distinction; check before collapsing.)

---

## Path search / performance

### [HIGH] [CMP-16] Path-walker discards `worker.is_cancelled` between BATCH=512 emit and next dir
**File:** `path_search.py:146-174`
**Problem:** Cancellation is checked once per *directory*, not per file. With BATCH=512 and very wide directories (e.g. node_modules at root if `ignore` is overridden), the worker can process tens of thousands of files between cancellation checks. Worse, the post-message path (`self.post_message(self.Batch(query, buf, final=False))`) does not return after a cancel — only the next directory boundary catches it. If the user dismisses the overlay mid-walk, the worker keeps posting Batches; the consumer drops them at the `message.query != self._current_batch_key` guard, but each batch still pays mid-loop cost. Comment says "Per-file checks cost more than the walk itself on warm caches" — that's the right tradeoff for *small* dirs, but for one fat dir the cancellation latency is unbounded.
**Fix:** add a `if worker.is_cancelled: return` check inside the inner `for name in filenames` loop, but only once per BATCH (e.g. when `len(buf) % 64 == 0`). Cost is one branch per 64 files; latency bound drops from "until next dir" to "64 files".

### [MED] [CMP-17] `_iwalk` is a stack-based DFS but yields `_dirnames` that the caller doesn't use
**File:** `path_search.py:191-225`
**Problem:** `_iwalk` returns `(dirpath, dirs, files)` matching `os.walk` shape, but the consumer only reads `dirpath` and `filenames`. Yielding `dirs` is dead data — about 50% of the directories scanned have many subdirs, and constructing+yielding the `dirs` list is allocation overhead. Since `_iwalk` pushes the dirs onto its own stack, the yielded `dirs` is purely vestigial os.walk compatibility.
**Fix:** drop `dirs` from the yield tuple and update `_walk` to unpack `(dirpath, _dirnames, filenames)` → `(dirpath, filenames)`. Saves one list allocation per directory.

### [MED] [CMP-18] `_resolve_path_search_request` is called once per batch arrival; recomputes the same anchor/base traversal repeatedly
**File:** `input/_path_completion.py:154-202, 256-290`
**Problem:** `on_path_search_provider_batch` calls `_resolve_path_search_request(cwd=self._current_search_cwd)` for every incoming batch. The function does the `while not base.exists()` traversal which can hit the disk (10 cycles of `Path.exists()` + `is_dir()`). For a path search that returns 20 batches, this is 200 redundant disk hits. The same `_PathSearchRequest` could be computed once when the walk is dispatched and cached on `self`.
**Fix:** stash the resolved `_PathSearchRequest` on `self._current_request` in `_fire_path_search`, read it back in `on_path_search_provider_batch` and `_push_to_list`. Invalidate on token bump.

### [LOW] [CMP-19] `BATCH=512` posts 512 PathCandidate dataclass allocations before the first user-visible draw
**File:** `path_search.py:137, 166`
**Problem:** First-batch latency target is <50 ms. PathCandidate is `@dataclass(frozen=True, slots=True)` — instantiation is fast but 512 of them is ~0.5 ms of pure-Python alloc on a slow box. Concept does not pin BATCH; PRF notes don't either.
**Fix:** consider lowering BATCH to 128 for first-batch (then ramp). Or remove — this is a micro-opt and the current 512 is fine for warm-cache cases. (Document the rationale in a comment so future readers don't second-guess.)

---

## History / draft

### [MED] [CMP-20] `_save_to_history` resets `_history_idx = -1` after the disk write fails roll-back
**File:** `input/_history.py:114-159`
**Problem:** Order: (1) remove existing entry, (2) `_history_idx = -1`, (3) append, (4) attempt disk write, (5) on OSError, pop + reinsert at `_removed_idx`. After rollback, `_history_idx` is left at `-1` even though the user's intended new entry was *not* persisted. Subsequent Up-arrow will navigate the rolled-back history; the user has no signal that their last submit was not persisted (the `_on_history_write_error` flash fires once per session). For the case where the user submits identical text twice and the second write fails, the rollback re-inserts the entry at its original index, but the in-memory list ordering may now disagree with what was visible to the user during the submit.
**Fix:** snapshot `_history_idx` before mutation; restore it on rollback. Also, surface the "last entry not persisted" warning per-failure (not per-session) since the user may submit important text and miss the single-shot flash.

### [LOW] [CMP-21] `_load_history` clears `_ghost_legend_shown` only when `deduped` is empty
**File:** `input/_history.py:108-110`
**Problem:** Concept §drift #5: "Clearing history does not re-arm the legend... Consider tying the gate to first ghost in this session has been seen with explicit reset." The code re-arms `_ghost_legend_shown=False` only when the loaded history file is completely empty (`if not deduped`). If the user clears history out-of-band (truncates the file but leaves it non-empty, or has a 1-entry file) the legend stays suppressed.
**Fix:** either always reset on `_load_history`, or remove the reset entirely (tie to a session-start signal). Today it's neither — a partial reset triggered by a rare edge case.

### [LOW] [CMP-22] `set_skills` reassigns the class-level `_skills` annotation each call
**File:** `input/_history.py:187-192`
**Problem:** `self._skills: list = list(candidates)` re-annotates the type each invocation. Harmless but cluttered; just `self._skills = list(candidates)`.
**Fix:** strip the `:list` annotation; it's already declared on `_AutocompleteMixin`.

---

## Key bindings / focus

### [MED] [CMP-23] `on_focus` redirect uses `self.blur()` then `top.focus()` — race with Textual's focus refocus
**File:** `widget.py:117-131`
**Problem:** When a focus-capturing modal is on the stack, the redirect calls `self.blur()` and then `top.focus()`. Textual's focus manager may immediately re-focus the input on the next frame if the modal does not retain focus, producing a focus-flicker loop. The `event.stop()` at line 129 (WID2-20) helps, but `event.stop()` does not prevent Textual from re-issuing focus events from the focus manager. The pre-existing `top_modal()` may return a widget that itself is being torn down, in which case `top.focus()` is a no-op and the input regains focus on the next loop.
**Fix:** when redirecting, check `top.is_mounted and top.has_focus is False` before calling `.focus()`; if the modal cannot accept focus, fall through to `event.stop()` only (drop the focus rather than chase it).

### [LOW] [CMP-24] `ctrl+g` and `ctrl+u`/`ctrl+k` use `priority=True` but compete with global app bindings
**File:** `widget.py:104-113`
**Problem:** `Ctrl+G` is `priority=True` for abort-rev-search, but the app may have other ctrl+g bindings (e.g. a generic "go" action). Priority makes the input win only when focused. Documentation note: the BINDINGS block does not enumerate the conflict matrix. Concept doc §17 cites Alt+Up/Alt+Down for turn jump but no other priority bindings.
**Fix:** add a comment listing the rationale for priority=True on each binding so future audits know they are intentional vs accidental priority promotions.

### [LOW] [CMP-25] `_on_key` "c" branch queries UsageOverlay on every "c" keystroke
**File:** `widget.py:771-781`
**Problem:** On every `c` keypress, the code does `self.app.query_one(UsageOverlay)` (a DOM walk) to check `--visible`. Most users type `c` thousands of times per session. The query is O(DOM size) per keypress. Cheaper to cache a boolean on app level (`app._usage_overlay_visible`) and read it.
**Fix:** stash overlay-visible state on the app as a flag; have UsageOverlay update it in its show/hide methods.

---

## Image / attachment bar

### [MED] [CMP-26] `AttachmentBar.add_image` calls `Path.resolve()` on every add — symlink walk + stat
**File:** `widgets/inline_media.py:533-539`
**Problem:** `_dedupe_key` resolves the path (follows symlinks, requires existence). For 40-image bursts (common on drag-drop), 40× `resolve()` + `stat()` syncly on the event loop. `_dedupe_key` is called from `add_image`, `remove_image`, and `update_images` (twice per image — once for dedupe, once for path tracking). Concept §inbound `_MAX_THUMBNAILS=40` cap is reached easily.
**Fix:** lazy-resolve only when constructing the key tuple; cache the resolved path on the chip itself. For batch operations, resolve once per unique path.

### [MED] [CMP-27] `ImageBar.update_images` diff-mounts but doesn't reorder existing chips
**File:** `widgets/image_bar.py:126-166`
**Problem:** The diff-mount loop assigns `current[path]._index = i` for kept chips, but does not re-`mount` them at the new position. So the DOM order of kept chips is fixed at first-mount time; the `_index` attribute is the only thing that tracks order. If the watcher service reorders `attached_images`, the chips visually stay in their old positions while their indices say otherwise — confusing for keyboard nav.
**Fix:** when `current[path]._index != i`, call `self.move_child(chip, before=...)` to keep DOM order in sync with the desired list. Or document that ImageBar does not preserve order intentionally.

### [LOW] [CMP-28] `_highlight_existing` schedules a 0.6s remove_class timer that won't be cancelled on unmount
**File:** `widgets/inline_media.py:686-692`
**Problem:** `set_timer(0.6, lambda: chip.remove_class("--highlight-pulse"))` is fire-and-forget. If the chip unmounts within 0.6 s, the lambda's `chip.remove_class` runs on a detached widget. Textual silently ignores (typically), but the `il-timer-exempt` justification ("remove_class idempotent") is weak — it's not about idempotence, it's about whether calling DOM ops on a detached widget is safe across Textual versions.
**Fix:** store the timer on the chip and cancel it in `on_unmount`. Or check `chip.is_mounted` inside the lambda.

---

## Clipboard / silent swallows

### [LOW] [CMP-29] `ClipboardService.read_text` swallows pyperclip exceptions with `_log.debug`
**File:** `services/clipboard.py:58-67`
**Problem:** When pyperclip fails (no clipboard tool installed), the user gets `text=""` silently — same as "clipboard empty". The fallback flow dispatches `""` so callers cannot distinguish "no clipboard tool" from "clipboard is empty". Concept §cross-surface coupling for clipboard doesn't exist (not strictly composer territory), but the composer middle-click path calls `safe_run` for primary selection without surfacing a user-visible message when the tool is missing either (`widget.py:246-249`).
**Fix:** dispatch a sentinel (e.g. `None` instead of `""`) when the clipboard tool itself is missing; let callers decide whether to flash a hint. Today the suppression conflicts with Rule 12 (Fail loud).

---

## Concept doc drift

### [MED] [CMP-30] Concept §KIND-axis-gates claims `_update_autocomplete` early-returns in REV_SEARCH/LOCKED but code does not
**File:** `docs/composer-concept.md` §KIND lines 188-191; `input/_autocomplete.py:33-92`
**Concept clause:** "In REV_SEARCH and LOCKED: `_update_autocomplete` early-returns; no detection happens."
**Problem:** Code does not contain that early return. See CMP-11 above. Either fix the code or fix the doc; current state is documented drift.
**Fix:** add `if self._rev_mode or self.disabled: return` at the top of `_update_autocomplete` (preferred — matches the stated semantics) or update the concept doc to reflect that REV_SEARCH/LOCKED gate happens upstream via `_history_loading` and `_on_key`'s `disabled` guard (with the gap that `on_text_area_changed` from `load_text` is not gated).

### [LOW] [CMP-31] Concept §drift #5 (A12 ghost legend reset) still open but `_load_history` does a partial reset
**File:** `docs/composer-concept.md` §drift §5; `input/_history.py:108-110`
**Problem:** Drift §5 says "Clearing history does not re-arm the legend." but `_load_history` *does* reset `_ghost_legend_shown` when `deduped` is empty. Drift item is stale by half; the partial reset (CMP-21) is undocumented.
**Fix:** update drift §5 to acknowledge the partial reset, or remove the partial reset entirely.

---

## Notable strengths

- **Single-write-site for ASSIST (`_resolve_assist`)** is well executed: tear-down/build-up structure makes mutual exclusion obvious, and the AST gate (SPEC-ASS) keeps the discipline enforced. PICKER rollback with `_resolve_assist_to_none` + deferred `update_suggestion` is a tidy resolution of the synchronous re-entry trap.
- **Path search token discipline (`_path_search_token`)** correctly tracks stale-batch invalidation through `_set_overlay_mode`, `_hide_completion_overlay`, and OVERLAY supersession (CMO5-16, CMO3-10). Bumping the token on slash-only switch is a non-obvious but correct move.
- **History rollback (`_save_to_history`)** snapshots `_removed_idx` before mutation so the in-memory list is restored on disk-write failure — careful work that goes beyond the typical try/except pattern.
- **Highlight preservation across batches (`_highlight_key`)** with type+display+command+insert_text tuple correctly differentiates slash aliases that share display strings.
- **`_iwalk` scandir-based DFS with deterministic alpha ordering and `follow_symlinks=False`** is the right call; the LIFO/reverse-push idiom for forward order is correctly commented.
- **Exception logging discipline**: every `except` block in this surface has a `# il-ex-1-exempt` justification or an `_log.debug/exception` call. The `_paste_guard` token pattern is clean.
- **Concept doc redundancy table** drives reviewable structural decisions; v1.4 changelog correctly closes drift items as they ship rather than letting them rot.
- **`_iwalk` per-entry OSError swallow** logs at debug with `exc_info` — correct severity for inaccessible subtrees during a recursive walk.
