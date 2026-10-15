# Partial Audit — Input / Composer Surface (2026-05-18 v2)

HEAD: `fc7975c38b7e6b5f1c2bec8e85e34e677e2684c6` (feat/textual-migration)
Canonical doc: `docs/composer-concept.md` v1.5
Scope: composer surface — `hermes_cli/tui/input/`, completion overlay/list/context, path search, fuzzy ranker, slash parser, context menus, cwd_strip, inline_prose ghost/rev-search bits.

Findings below are **new** relative to AUD3-IC (H-IC-1..4, M-IC-1..N, L-IC-1..N). Each cites file:line against HEAD.

---

## HIGH

### H-CMP-1 — `_on_paste` clears `_paste_in_flight` before subprocess result arrives, defeating the H-IC-1 / M-IC-2 lock

**Location:** `hermes_cli/tui/input/widget.py:887-911`

**Problem:** `_on_paste` sets `self._paste_source = "clipboard"` (line 890) and then immediately writes `self._paste_in_flight = False` (line 891). Comment says this "cancels any in-flight middle-click". The intent — discriminating the lock owner via `_paste_source` — is correct, but releasing `_paste_in_flight` synchronously means that **between line 891 and the in-flight `safe_run` callback returning**, a second middle-click `on_click` sees `_paste_in_flight is False`, passes the guard at `widget.py:310-311`, and fires a *second* `safe_run` subprocess. When the *first* (now-orphaned) subprocess returns to `_handle_paste_result`, it sees `_paste_source != "middleclick"` and discards itself (good), but the *second* subprocess then sets `_paste_in_flight = True` and races with the in-progress `await super()._on_paste(event)` line 910 — both will insert text. The H-IC-1 contract was "subprocess result locked out until cleared by _handle_paste_result"; releasing the lock here breaks that contract.

**Fix:** Do not write `_paste_in_flight = False` in `_on_paste`. The `_paste_source = "clipboard"` flip already neutralises the orphan callback (which checks source, not the lock); leave `_paste_in_flight` to be released by whichever callback fired last. Alternative: gate `_paste_in_flight = False` on `if self._paste_source != "middleclick"` so we only release the lock when we know no subprocess is pending — but that condition is always true here (we just set it to "clipboard"), so the simpler fix is to drop the assignment entirely.

**Test:** simulate middle-click that triggers `safe_run` → before its callback fires, dispatch terminal paste. Verify only **one** `insert_text` call lands (the clipboard paste); the orphan middle-click result is discarded; `_paste_in_flight` is False at the end of both flows.

---

### H-CMP-2 — `update_suggestion` ghost candidate scan is O(N·history) per keystroke; can exceed `_MAX_HISTORY=5000` at deep tail

**Location:** `hermes_cli/tui/input/_history.py:609-682` (`update_suggestion`), called from `widget.py:988` on every `on_text_area_changed`.

**Problem:** The loop at lines 653, 676 iterates `reversed(self._history)` and runs `startswith` on each entry. With `_MAX_HISTORY=5000`, every keystroke does up to 5000 string-prefix comparisons. Worse, in the multi-line branch (line 653), it does `entry.split("\n")[-1]` per entry — that's a fresh split + list allocation per history entry per keystroke. At a 5k history with a 200-char average entry this is ~1M chars scanned per keystroke. The frame-budget docstring on `_update_autocomplete` (4ms) is owned by autocomplete; `update_suggestion` has no budget guard and runs unconditionally on every text change.

**Fix:** (a) For single-line mode, early-out on entries shorter than `len(current)` (cheap `len` check before `startswith`). (b) For multi-line, cache `entry.split("\n")[-1]` once at history-load time into a parallel `_history_last_lines: list[str]`. (c) Wrap the call in `perf.measure("update_suggestion", budget_ms=2.0, silent=True)` so regressions surface.

**Test:** load 5000-entry history with `_MAX_HISTORY` worth of long multi-line entries; run `update_suggestion` on each character of a 40-char typed string; assert wall-time is bounded (use perf budget log) and no allocations grow per keystroke (record `len(gc.get_objects())` delta).

---

### H-CMP-3 — `_save_to_history` worker can corrupt history list if write completes after a *successful* later write

**Location:** `hermes_cli/tui/input/_history.py:142-247`

**Problem:** The generation guard (`_history_write_gen`) only protects the **rollback** closure (line 201). The success path (line 187, `os.replace(tmp_path, _HISTORY_FILE)`) does not check `_gen_cap` before committing. With `exclusive=True, group="history-save"`, Textual's WorkerManager cancels the prior worker — but `os.replace` is atomic and runs on a thread; if worker A is *already past* the cancel check and inside `os.replace`, worker B (scheduled afterwards with newer in-memory state) may finish first. Worker A then completes its `os.replace` last, overwriting worker B's payload with the **older** snapshot (A's `_snapshot = list(_self._history)` was taken when worker A started, before worker B's append). The on-disk file ends up missing B's entry.

`exclusive=True` per Textual docs only cancels at `worker.is_cancelled` checkpoints — `os.replace` has no such checkpoint.

**Fix:** Mirror the generation guard on the success path: capture `_gen_cap` (already present, line 152), and **before** `os.replace`, re-check `_self._history_write_gen == _gen_cap` under a brief main-thread marshal (`safe_call_from_thread` to read), or store the generation alongside the snapshot and only `os.replace` if `_gen_cap == _self._history_write_gen`. Simplest: serialise the disk write through a single-slot `threading.Lock` and the generation check.

**Test:** start worker A (snapshot S1); call `_save_to_history` again before A's `os.replace`; assert that A's `os.replace` no-ops when `_gen_cap != _history_write_gen`, so the final disk content matches B's snapshot. Use `monkeypatch` to inject a delay before `os.replace`.

---

### H-CMP-4 — Re-entry of `_update_autocomplete` via `self.value = new_value` in `action_accept_autocomplete` is suppressed only by chance

**Location:** `hermes_cli/tui/input/_autocomplete.py:301-308`

**Problem:** The accept path sets `self._history_loading = True` then writes `self.value = new_value` (line 304). The comment claims this prevents `on_text_area_changed` from running the stash-invalidation block — but `on_text_area_changed` (widget.py:915) **only short-circuits its history/draft-stash branches when `_history_loading`**; it still runs `_update_autocomplete()` at line 986 unconditionally. The re-entry guard inside `_update_autocomplete` (trigger equality, autocomplete.py:50) is what actually prevents the loop — but the new value typically has a *different* trigger context (e.g. SLASH_COMMAND with trailing space → NATURAL), so the equality guard does **not** fire. The result is a real second `_update_autocomplete` call inside the accept path, which immediately tries to `_resolve_assist(AssistKind.NONE)` — that's identical to what line 308 does next, so the bug is masked. But any future caller that runs `_update_autocomplete` with side-effects (e.g. opening a different overlay because the new text is a path) will see a one-frame flicker through OVERLAY→OVERLAY transitions.

**Fix:** Either (a) set `self._suppress_autocomplete_once = True` before the value write so the re-entry is explicit and self-documenting, or (b) extend the `_history_loading` short-circuit at widget.py:986 to also skip `_update_autocomplete` (the spec already treats loading as a "do nothing reactive" state).

**Test:** patch `_update_autocomplete` to count calls; run accept on a slash candidate; assert call count is exactly 1, not 2. Run accept on a path candidate where the resulting text matches PATH_REF (e.g. `@foo` accept → cursor lands at `@foo `, which is still PATH_REF detection on the head); verify no second OVERLAY transition fires.

---

## MEDIUM

### M-CMP-1 — `_compute_mode` reads `self.cursor_position` which is a derived property; mode flips on every cursor move even with unchanged text

**Location:** `hermes_cli/tui/input/widget.py:1074-1089`

**Problem:** Line 1081 calls `_BASH_PREFIX_RE.match(self.value[:self.cursor_position])`. `cursor_position` walks `self.text.split("\n")` (line 622) — O(N) in line count, allocates a list. `_compute_mode` is called from `on_text_area_changed` (line 984), `watch_assist` (line 1110), `_set_input_locked` (line 457), and `action_rev_search` (line 346). It's not called on every cursor-only move, but each invocation cost the full text-walk. Also: in BASH mode, moving the cursor past column 0 within the line (no text change) is irrelevant — what matters is the leading char. The current implementation re-evaluates the whole prefix every time.

**Fix:** Cache `_is_bash` reactive (`reactive(False)`) populated in `on_text_area_changed` by reading `self.value[:1]` only when row 0 col is involved. Or simpler: just use `self.text.startswith("!")` (any text starting with `!`, then word-char check via `_BASH_PREFIX_RE.match(self.text)`), avoiding the cursor-prefix slice — `_BASH_PREFIX_RE` (line 17 of `_constants.py`) is `!\w` which matches at position 0 only, so the prefix slice was never necessary.

**Test:** assert `_compute_mode()` calls do not allocate a list per call (via `tracemalloc` snapshot diff). Verify BASH detection still works for `!ls`, fails for `! ls`, `!important` works as a word-char per CMP-11.

### M-CMP-2 — `_handle_paste_result` race: `self.disabled` is checked *after* `_paste_source` is cleared

**Location:** `hermes_cli/tui/input/widget.py:323-337`

**Problem:** Lines 327-328 clear `_paste_source = None` before checking `is_mounted` and `disabled`. If the result arrives at an instant the composer has been locked (`disabled = True`), the function correctly returns early (line 333-335) but `_paste_source` has already been nulled — there is no harm here, just a subtle ordering smell. A second concurrent `_on_paste` (clipboard path) that runs between `was_cancelled` calc and the disabled check sees an inconsistent state where `_paste_source` is None but `_paste_in_flight` is still True from the middle-click. The bigger issue is that `was_cancelled` is computed against the freshly-set `"middleclick"` baseline; if `_on_paste` flipped source to `"clipboard"` between line 327 and 328, the calculation is correct but a third concurrent paste finds an inconsistent state.

**Fix:** Capture `prev_source = self._paste_source` first, then check mounted/disabled, then null out and either insert or skip. Order: probe → exit-conditions → state-mutate.

**Test:** call `_handle_paste_result` with widget `disabled=True`; assert that `_paste_source` is **not** modified (lock state preserved for the in-flight paste owner).

### M-CMP-3 — `_path_search_token += 1` is not atomic with `_path_overlay_pending = False` in `_resolve_assist(NONE)`

**Location:** `hermes_cli/tui/input/widget.py:521-524`

**Problem:** The two writes (`_path_overlay_pending = False`, `_path_search_token += 1`) are intended to make a stale batch arriving after dismiss unable to re-promote OVERLAY (cited as H-IC-2). They are not atomic with respect to the worker thread — a batch can arrive between the two writes. `on_path_search_provider_batch` first checks `message.query != self._current_batch_key` (line 298), which incorporates the token via `f"{token}:{request.batch_key}"` (line 242), so the **token check is the actual gate** and `_path_overlay_pending = False` is belt-and-braces. The order is currently `pending = False` **before** token bump — meaning the batch can still slip through with the old token if it arrives *between* the two lines. Token bump should come first.

**Fix:** swap the order: `self._path_search_token += 1` first (invalidate the worker), then `self._path_overlay_pending = False` (release the promotion flag). Same ordering in `_resolve_assist(OVERLAY)` (lines 540-544) and `_hide_completion_overlay` (lines 96-97).

**Test:** monkey-patch `on_path_search_provider_batch` to log token comparisons; race a worker batch dispatch against `_resolve_assist(NONE)`; assert the late batch sees a token mismatch every time.

### M-CMP-4 — `_rev_apply_match` finds suffix via `entry.find(query)` — first occurrence wins; cycling through multi-match entries broken

**Location:** `hermes_cli/tui/input/_history.py:378-379`

**Problem:** `pos = entry.find(query)` always returns the **first** occurrence. If a history entry contains `query` twice (e.g. `git commit foo && git commit bar` with query `git commit`), cycling backwards through history shows only the first match position; the prefix/suffix split is wrong for the user's actual interest. Bash's `reverse-i-search` matches *any* position but highlights the first; users typing further refines. The bigger correctness issue: if the user types and the query later matches an entry at a different position than `find` returned, the ghost prefix/suffix is inconsistent with what the visible cursor implies.

**Fix:** Document that `find` returns first occurrence (acceptable bash-mimic) **or** introduce a per-entry "current match position" that advances on Ctrl+R when the same entry is hit again. Minimum fix: a comment at line 378 explaining the first-occurrence semantics.

**Test:** history entry `"a x b x c"`, query `"x"` — assert prefix `"a "`, suffix `" b x c"`; cycling again on same entry does not change position (documented behaviour, not a regression).

### M-CMP-5 — `_rev_apply_match` uses `match_positions.index(idx)` — O(N) on each match application

**Location:** `hermes_cli/tui/input/_history.py:399-403`

**Problem:** `match_positions: list[int]` is in monotonic order (built by enumerate at line 519). Looking up `idx` via `.index()` is O(N) when a `bisect` on a sorted list is O(log N). M-IC-6 cached the list to avoid rebuilds, but the per-lookup cost is still linear in history size.

**Fix:** Use `bisect.bisect_left(match_positions, idx)` (list is monotonic by construction); equality check on returned position.

**Test:** mock `_rev_apply_match` calls on a 5000-entry history with 200 matches; assert ordinal lookup time scales sub-linearly vs history size.

### M-CMP-6 — Slash overlay accept path replaces entire `self.value` losing leading whitespace consumers depend on

**Location:** `hermes_cli/tui/input/_autocomplete.py:267-274`

**Problem:** Slash branch sets `before = ""` implicitly via `new_value = c.command + tail + after`. Any text **before** the trigger (which `detect_context` forbids for SLASH_COMMAND since `_SLASH_RE` is anchored `^/`) is discarded — that's correct. But the path branches (lines 285-295) reconstruct `before = self.value[:trig.start]` (or `trig.start - 1`). Inconsistency: slash discards "before"; path keeps "before". If a future change allows mid-string slash detection (e.g. SLASH_SUBCOMMAND extends), this loses text. The discrepancy is currently safe but is structurally fragile — there's no assertion that `trig.start` for slash is always `1`.

**Fix:** Assert `trig.start == 1` in the SlashCandidate branch (line 267), or reconstruct uniformly via `self.value[:trig.start - 1]`-style splice with a slash-specific marker.

**Test:** synthesise a SLASH_COMMAND trigger with `trig.start != 1` (via direct construction); assert accept either raises or correctly preserves the prefix.

### M-CMP-7 — `_show_path_completions` deletes overlay items via `_push_to_list([])` before fire-search timer; users lose mid-typing selection when stale list races

**Location:** `hermes_cli/tui/input/_path_completion.py:248-257` (`_fire_path_search`)

**Problem:** Comment (line 274-275) claims selection is preserved across keystrokes because clear happens in `_fire_path_search` not on keystroke. But `_fire_path_search` clears via `self._push_to_list([])` (line 251) **before** the worker batch arrives (line 252 `provider.search` returns immediately; batches arrive asynchronously). For the 120ms debounce window then the ~50ms first-batch latency, the user sees no items at all. Mid-typing selection is preserved at the `clist.highlighted` level — but `watch_items` (line 363) is the only thing that preserves selection across batches (M-CMO5-16 logic at line 382-389), and clearing to empty resets `highlighted = -1` at line 391.

**Fix:** Move the `_push_to_list([])` clear into `on_path_search_provider_batch` at the moment of the *first* batch arrival, not at debounce-fire. Until first batch, leave the old items visible with the shimmer overlay (P0-A) to indicate refresh — this matches the doc claim.

**Test:** type `@a` → wait for batch → type `@ab` → before batch arrives, check `clist.items` is non-empty (old `@a` results still visible); when `@ab` batch arrives, list replaces.

### M-CMP-8 — `cwd_strip.strip_cwd` is vulnerable to `__HERMES_CWD_<hex>__` injected from user paste or model output

**Location:** `hermes_cli/tui/cwd_strip.py:18-31`

**Problem:** The regex `__HERMES_CWD_([0-9a-f]{8,32})__(.*?)__HERMES_CWD_\1__` matches anywhere in output. A model that emits or a user that pastes the token sequence can spoof a CWD update — `cwd` will become whatever string is between the tokens. The token format is documented (architecture spec §5.6.1) but there's no authentication (hex tag length 8-32 is small, brute-forceable). If consumers of `strip_cwd` make security decisions based on the returned cwd (e.g. resolving `cd` paths), this is a privilege escalation surface.

**Fix:** (a) Document that `strip_cwd` output is *advisory* — never use returned cwd for filesystem-side-effecting actions without independent validation. (b) Add a top-of-output check: only strip CWD tokens from shell-tool output (where the agent injected them), not from chat content. (c) Consider HMAC-signing the tag with a per-session secret.

**Test:** pass user text `"__HERMES_CWD_deadbeef__/tmp/evil__HERMES_CWD_deadbeef__"` to `strip_cwd`; assert that callers (search for `strip_cwd` consumers) do not blindly trust the cwd. **Note:** this is a defensive call-site review, not a `cwd_strip.py` fix per se.

### M-CMP-9 — `_save_to_history` synchronous-fallback rollback misses dedup-restore index reordering

**Location:** `hermes_cli/tui/input/_history.py:231-247`

**Problem:** When `run_worker` itself fails to schedule (line 231 except), rollback at lines 238-247 pops the tail (correct), reinserts `_removed_idx` at original position (correct). But `_history_idx = _prev_history_idx` (line 242) — this restoration assumes the in-memory state matches pre-`_save_to_history`. The append (line 162) is undone by `pop`, the dedup-remove (line 157) is undone by `insert`. But `_history.append` may have triggered the clamp at line 164-165 (`self._history = self._history[-_MAX_HISTORY:]`). If the history was at the cap before this call, the head entry was dropped — rollback does not restore it.

**Fix:** Capture a slice reference `_pre_clamp = list(self._history)` at line 162 (before append), restore the full pre-call state on scheduling failure: `self._history = _pre_clamp`. Cheap copy in the rare scheduling-fail path.

**Test:** fill history to `_MAX_HISTORY`; monkey-patch `run_worker` to raise; call `_save_to_history(new_entry)`; assert `len(self._history) == _MAX_HISTORY` AND the original head entry is preserved.

### M-CMP-10 — `_rev_search_find`'s "had_match" sentinel uses last-resolved `_rev_match_idx`, not "did this search find anything"

**Location:** `hermes_cli/tui/input/_history.py:546-562`

**Problem:** Line 546 computes `had_match = 0 <= self._rev_match_idx < len(self._history)`. This reflects whether the *previous* search resolved to a valid idx, not whether the current search session has ever matched. After a query edit that wipes all matches, the previous valid idx may still be in range — the function shows "no more matches" (cycling boundary message) when in fact the new query has zero matches (initial-state message). Distinction matters: "no more matches" implies cycling history; "no match" implies query has no hits.

**Fix:** Use `bool(self._rev_match_positions)` as the sentinel — empty positions means zero matches for the current query.

**Test:** rev-search with query `"x"` matches 3 entries; cycle to end; edit query to `"zzzzzz"`; assert hint shows "no match" not "no more matches".

### M-CMP-11 — `on_text_area_changed` file-drop path runs *after* `_sync_height_to_content`, causing a one-frame layout flash

**Location:** `hermes_cli/tui/input/widget.py:915-953`

**Problem:** Line 917 `_sync_height_to_content()` runs first. If the dropped text is a multi-line path that just got pasted, the widget briefly grows to multi-row, then the file-drop branch at lines 937-953 calls `load_text("")` reverting to single-row. One frame of layout glitch.

**Fix:** Move the file-drop detection branch (lines 937-953) to run **before** `_sync_height_to_content`. The detection is cheap (regex on first chars) — pay it before paying for layout.

**Test:** patch `_sync_height_to_content` to count invocations; paste a multi-line file path; assert no transient `max_height > 1` was applied.

### M-CMP-12 — `_idle_placeholder` reset path missing after width-narrowing transition (CMP-1)

**Location:** `hermes_cli/tui/input/widget.py:404-409`, called from `on_resize` line 294

**Problem:** Under 60 cols (narrow), placeholder becomes `"Type a message  ·  ? for help"`. When the terminal widens back over 60, placeholder reverts to `_idle_placeholder` (default Type-a-message banner). The reactive trigger is `on_resize → _refresh_placeholder`. But `on_resize` fires only on size change; if a skin/theme update changes `_idle_placeholder` text without firing a resize, the narrow form is shown forever despite width permitting full form. Not exercised today (placeholder is constant per session) but a future skin-driven placeholder would break.

**Fix:** Add `_refresh_placeholder()` to the skin-change subscriber path (`_inject_bash_prefix_style` or sibling).

**Test:** mock-resize narrow → wide → patch `_idle_placeholder` → assert refresh picks up new text on next placeholder-touching event.

### M-CMP-13 — Context menu `show()` token guard does not invalidate pending coroutines on `dismiss_overlay()` *before* await points

**Location:** `hermes_cli/tui/context_menu.py:210-308`

**Problem:** `dismiss_overlay` (line 331) bumps `_show_token`. But `show` checks the token *only at lines 267 and 294*, both after `await`. A `show` coroutine that has passed line 294 but not yet completed `self.add_class("--visible")` / `self.focus()` (lines 307-308) cannot be aborted. If `dismiss_overlay` fires in this window (e.g. user presses Esc during the second-await reflow), the menu still becomes `--visible` after the dismiss completed, leaving a stuck visible menu with no modal stack entry.

**Fix:** Add a third token check immediately before `self.add_class("--visible")` at line 307. Or wrap lines 274-308 in a single token-checked block.

**Test:** start `show` coroutine; before line 307 fires, call `dismiss_overlay`; assert menu is NOT visible after `show` completes.

### M-CMP-14 — Slash subcommand fragment normalised on key but compared against verbatim option list — case-sensitivity drift

**Location:** `hermes_cli/tui/input/_history.py:583-589`

**Problem:** M-IC-1 fix correctly keeps option values verbatim (line 297). Comparison at line 589 lowercases the fragment but calls `o.lower().startswith(norm_frag)` — that's fine. But `_show_subcommand_completions` is **only called via `_update_autocomplete`** for SLASH_SUBCOMMAND triggers; the trigger regex `_SLASH_SUBCMD_RE = r"^/([\w-]+)\s+([\w-]*)$"` (completion_context.py:57) restricts subcommand fragments to `[\w-]*` — no spaces, no special chars. A model name like `claude-3.5-sonnet` (contains `.`) cannot be reached as a subcommand fragment because `.` is not in `\w` and not in the literal `-` char class. The fuzzy filter inside `_show_subcommand_completions` filters by `startswith` only — fine, but the user typing `/model claude-3.5` never reaches this code because the regex fails earlier and falls back to SLASH_COMMAND.

**Fix:** Extend `_SLASH_SUBCMD_RE` to include `.` in the second group: `^/([\w-]+)\s+([\w.\-]*)$`. Alternatively, recognise it as user-visible behavior gap and document.

**Test:** type `/model claude-3.5` → assert `detect_context` returns SLASH_SUBCOMMAND with fragment `claude-3.5`, not SLASH_COMMAND.

### M-CMP-15 — `parse_slash_command` flash_fn called on *fallback* but not on bare `/`

**Location:** `hermes_cli/tui/services/_slash_parse.py:35-44`

**Problem:** Bare `/` (line 35-37) logs a warning but does not call `flash_fn` even if provided. The shlex-fallback path (lines 40-44) calls flash. Inconsistent feedback — user typing just `/` gets nothing; user typing `/foo "unclosed` gets a flash. Both are user-input errors; both should be surfaced or both should be silent. Today, `handle_tui_command` passes `flash_fn=app._flash_hint`.

**Fix:** Either add `flash_fn("Type a command after /", 1.5)` at line 37, or remove the flash from the shlex fallback for consistency. Recommended: add the flash for bare slash since users are likely to hit it.

**Test:** `parse_slash_command("/", flash_fn=mock)`; assert mock called with helpful message.

---

## LOW

### L-CMP-1 — Spurious `if "\n" in self._rev_query` check on a single-line write site

**Location:** `hermes_cli/tui/input/_history.py:622-625`

**Problem:** `update_suggestion` writes `self._rev_query = self.text` then checks `if "\n" in self._rev_query`. The query came from `self.text`, so the check is equivalently `if "\n" in self.text`. Cosmetic — reading from the just-written reactive is unnecessary indirection.

**Fix:** `if "\n" in self.text:`. Avoids the reactive read.

### L-CMP-2 — `_NO_MATCH_PREFIX` and `_EMPTY_REASON_TEXT[""]` are identical literals; one source duplicates

**Location:** `hermes_cli/tui/completion_list.py:59,77`

**Problem:** Lines 59 and 78 both declare `"  no results"`. The dict lookup at line 439 falls through to `_NO_MATCH_PREFIX` only when reason key is missing — but `""` is a present key with the same value. Drift risk: editing one will not edit the other.

**Fix:** `_EMPTY_REASON_TEXT[""] = _NO_MATCH_PREFIX` to single-source.

### L-CMP-3 — `_iwalk` follows `entry.is_dir(follow_symlinks=False)` but does not check symlink-loops on `dirpath` itself

**Location:** `hermes_cli/tui/path_search.py:194-229`

**Problem:** Entry-level symlink check is correct (line 212), but the initial `root` arg can itself be a symlink loop (e.g. `root` resolves to a symlink whose target loops back into `root`). The walker still pushes the loop-back dirs onto the stack since the first entry's `is_dir(follow_symlinks=False)` is False (a symlink yields as file). Safe for symlink leaves, vulnerable only if `root` itself is constructed such that target is a real dir but the directory tree contains a cycle through non-symlink hardlink loops (very rare).

**Fix:** Track visited inode set: `visited = set()`; `visited.add((stat.st_dev, stat.st_ino))` per dirpath, skip if seen. O(N) memory, prevents the pathological loop.

### L-CMP-4 — `_rev_search_count_matches` and `_rev_match_positions` build duplicate work

**Location:** `hermes_cli/tui/input/_history.py:497-501,515-521`

**Problem:** `_rev_search_count_matches` (line 497) iterates `self._history` with `query in e` to count. Then `_rev_match_positions` (line 519) iterates again to find positions. Two passes when one would suffice: `_rev_match_positions = [i for i, e in enumerate(history) if query in e]` then `_rev_total_matches = len(_rev_match_positions)`.

**Fix:** drop the dedicated `_rev_search_count_matches` and derive total from positions.

### L-CMP-5 — `_history` worker `_apply` closure doesn't check `_history_loading` before overwriting

**Location:** `hermes_cli/tui/input/_history.py:121-125`

**Problem:** `_apply` (line 121) sets `_self._history = loaded`. If the user already started typing and triggered a `_save_to_history` between worker schedule and `_apply` arrival, the save's appended entry is wiped by the loaded list. Today `_save_to_history` is gated by `_history_loading=True` only inside `update_suggestion` / `action_history_prev/next`, not at the save itself. Race window is small but real.

**Fix:** `_apply` should merge: `_self._history = loaded[-_MAX_HISTORY:] + [e for e in _self._history if e not in loaded]` — or, simpler: gate the entire save path with "history not yet loaded" check that defers the save into a queue.

### L-CMP-6 — `_BASH_PREFIX_RE` evaluation in `on_text_area_changed` slices `self.value` twice per keystroke

**Location:** `hermes_cli/tui/input/widget.py:980` and `1081`

**Problem:** Line 980 slices `self.value[:self.cursor_position]` to detect bash mode toggle; `_compute_mode` (called immediately at line 984) re-slices the same prefix at line 1081. Two property accesses + two slice allocations.

**Fix:** compute once at line 980, pass to `_compute_mode(is_bash=_is_bash)` as keyword arg.

### L-CMP-7 — `_clear_assist_for_drop` uses `getattr` resolver lookup; resolver is a method, always present

**Location:** `hermes_cli/tui/input/widget.py:339-343`

**Problem:** `getattr(self, "_resolve_assist", None)` then `if callable(resolver)` — `_resolve_assist` is a defined method on the class (line 483), always callable. The defensive lookup is dead code.

**Fix:** call `self._resolve_assist(AssistKind.NONE)` directly.

### L-CMP-8 — `_dym_timer` cancellation on every keystroke (`_cancel_dym_timer` at widget.py:985) bumps Textual's timer manager unnecessarily

**Location:** `hermes_cli/tui/input/widget.py:985`

**Problem:** Every text change calls `_cancel_dym_timer`. The timer is None most of the time (only set on a missed-slash hint window). The cancellation is a no-op then but still touches the attribute.

**Fix:** `if self._dym_timer is not None: self._cancel_dym_timer()` — single attr check vs method-call overhead.

### L-CMP-9 — `action_history_prev` sets `_suppress_autocomplete_once = True` AFTER the empty-history guard; comment says "after early-return guard"

**Location:** `hermes_cli/tui/input/widget.py:1024-1037`

**Problem:** The CO-1 comment (line 1026-1027) says set "AFTER" early-return guard. The guard at line 1024 returns when `disabled or not self._history`. The suppression at line 1028 fires after that — correct per comment. But the `_history_idx > 0` branch returns at line 1036 *without* clearing `_suppress_autocomplete_once`, so the next `on_text_area_changed` will still skip autocomplete even though no history load happened. Minor: next keystroke recovers.

**Fix:** clear `_suppress_autocomplete_once = False` on the line 1036 early return path, or scope the suppression flag to only the branches that actually load history.

### L-CMP-10 — `ContextMenu.dismiss_overlay()` `_show_token += 1` happens after the visibility check — late show() coroutines may still mount

**Location:** `hermes_cli/tui/context_menu.py:328-332`

**Problem:** Line 328 returns early if `not has_class("--visible")`. So dismiss on a not-yet-visible menu (still in `show()` coroutine) does NOT bump `_show_token`. The show coroutine then completes and adds `--visible`. This is the same window as M-CMP-13.

**Fix:** unconditional `_show_token += 1` at the top of `dismiss_overlay`, before the visibility check.

### L-CMP-11 — `fuzzy_rank` empty-query branch uses `heapq.nsmallest` keyed on `c.display`; locale-blind alphabetical sort

**Location:** `hermes_cli/tui/fuzzy.py:43-45`

**Problem:** `nsmallest(limit, items, key=lambda c: c.display)` sorts by codepoint, not user locale. For non-ASCII filenames (e.g. German umlauts), this puts `z` before `ä` which breaks "alphabetical" user expectation.

**Fix:** `key=lambda c: locale.strxfrm(c.display)` — minor; the cost is non-trivial for 10k+ items, so accept as low priority.

### L-CMP-12 — `_path_completion._working_directory` cache key is `f"{cursor}:{fragment}"` — collisions possible when fragment contains `:`

**Location:** `hermes_cli/tui/input/_path_completion.py:153`

**Problem:** Cache key composition with bare `:` separator collides if a fragment contains `:` (Windows-style paths or pasted log lines). E.g. `cursor=5, fragment="C:/foo"` vs `cursor=5, fragment="C:" + ?fragment=`/foo"` — pathological but real.

**Fix:** use a tuple as the dict key: `self._cached_wd_key = (cursor, fragment)`. Eliminates the separator question.

### L-CMP-13 — `_iwalk` `ignore` set type-mismatch with docstring

**Location:** `hermes_cli/tui/path_search.py:195`

**Problem:** Signature declares `ignore: set[str]`, but call site at line 138 passes a `frozenset`. Function works (both are containers), but typing is misleading.

**Fix:** widen annotation to `frozenset[str] | set[str]` or just `Collection[str]`.

### L-CMP-14 — Comment "il-glyph-exempt: pre-DSR literal" appears on lines without any glyph (multiple sites in widget.py, completion_overlay.py)

**Location:** e.g. `widget.py:182,322,365,402,1118` and `completion_overlay.py:1`

**Problem:** Comment tokens propagate via copy-paste even where no exempt literal exists. Lint noise: gate sweep may treat them as evidence of intent.

**Fix:** sweep `il-glyph-exempt` comments; keep only where a glyph (non-ASCII) literal appears on the same line.

### L-CMP-15 — `_handle_paste_result` does not call `_sync_height_to_content` after insert; pasted text may overflow visible area until next keystroke

**Location:** `hermes_cli/tui/input/widget.py:323-337`

**Problem:** `insert_text` triggers `on_text_area_changed` (which calls `_sync_height_to_content`). But the `on_text_area_changed` chain runs through `_sanitizing` checks; if sanitization triggers a `load_text`, the height sync inside the sanitize branch runs but the *outer* call path returns at line 971 without calling `_sync_height_to_content` on the post-sanitize state. Subtle.

**Fix:** call `self._sync_height_to_content()` explicitly after `insert_text` returns in `_handle_paste_result`.

### L-CMP-16 — `widget.on_focus` swallows `AttributeError` from `self.app` access without logging

**Location:** `hermes_cli/tui/input/widget.py:132-133`

**Problem:** `except AttributeError: pass` with comment "pre-mount — no app yet". OK in theory, but a real AttributeError inside the try (e.g. `has_focus_capturing_modal` typo, modal API rename) is silently swallowed. The il-ex-1-exempt rule wants narrow excepts with clear intent — this one is narrow but lacks debug logging.

**Fix:** `_log.debug("on_focus pre-mount; skipped", exc_info=True)` inside the except.

### L-CMP-17 — `_save_to_history` log message at line 211 says "history rollback skipped: tail mismatch" — never references which entry

**Location:** `hermes_cli/tui/input/_history.py:211`

**Problem:** Diagnostic value would be improved by including `_text_cap` (the entry being saved) and `_self._history[-1] if _self._history else None`.

**Fix:** `_log.warning("history rollback skipped: tail mismatch; expected=%r tail=%r", _text_cap, ...)`.

### L-CMP-18 — Bidir-ghost `render_line` rebuilds `prefix_lines`/`suffix_lines` per line of the visible region — no memoization

**Location:** `hermes_cli/tui/input/widget.py:239-284`

**Problem:** Called once per visible row by Textual's compositor. For a 3-row composer this means up to 3 `.split("\n")` per render of the same `suggestion_prefix`/`suggestion`. With reactive invalidation via `watch_suggestion_prefix` (line 235), the cache lives at most until the next prefix change.

**Fix:** cache `_prefix_lines_cache`/`_suffix_lines_cache` in `watch_suggestion_prefix` and `watch_suggestion` (latter missing — see L-CMP-19).

### L-CMP-19 — `self.suggestion` is a plain str attribute; no reactive watcher invalidates the bidir-ghost line cache

**Location:** `hermes_cli/tui/input/widget.py:93`

**Problem:** `suggestion: str = ""` is class-level default, not a reactive. `watch_suggestion_prefix` (line 235) clears `_line_cache` on prefix changes, but writing `self.suggestion = suffix` (e.g. line 526) does **not** clear the cache. Bidir-ghost `render_line` reads `self.suggestion` (line 245) — stale renders possible until the next keystroke triggers a reflow.

**Fix:** Either promote `suggestion` to a reactive with a watcher that clears `_line_cache`, or call `self._line_cache.clear()` in `_resolve_assist` after the suggestion-write at lines 490, 512, 515, 526, 533, 547.

### L-CMP-20 — Concept doc claims COMPLETION never changes placeholder, but `_refresh_placeholder` does not consult `_completion_overlay_visible()` — drift §1 says CLOSED, code uses `assist == AssistKind.OVERLAY` (correct, but inconsistent with drift text)

**Location:** `hermes_cli/tui/input/widget.py:392-393`, `docs/composer-concept.md:312`

**Problem:** Drift §1 text uses `assist == AssistKind.OVERLAY` reading — but the rationale section still mentions `_completion_overlay_visible()`. Documentation drift, not code drift.

**Fix:** update concept doc §1 closure note to cite `self.assist == AssistKind.OVERLAY` only.

### L-CMP-21 — `_compute_mode`'s `assist = getattr(self, "assist", AssistKind.NONE)` defaults silently if reactive missing

**Location:** `hermes_cli/tui/input/widget.py:1086`

**Problem:** `assist` is a class-level reactive (line 229) — always present. The defensive `getattr` is dead. If it were ever absent, `AssistKind.NONE` is a sensible default, but the silent fallback masks setup bugs.

**Fix:** `assist = self.assist` (direct read); rely on AttributeError if class is malformed.

### L-CMP-22 — `_resolve_assist` redundant `try/except` on `status_ghost_suggestion` propagation — 4 copies of the same block

**Location:** `hermes_cli/tui/input/widget.py:491-495, 516-520, 527-531, 534-538, 548-552`

**Problem:** Five copies of `try: self.app.status_ghost_suggestion = … except Exception: _log.debug(...)`. DRY: extract `self._propagate_ghost_state(bool_value)`.

**Fix:** single helper method.

### L-CMP-23 — `_save_to_history` snapshots `self._history` inside the worker thread (`list(_self._history)` line 174) — reads main-thread state from worker

**Location:** `hermes_cli/tui/input/_history.py:174`

**Problem:** Comment says "cheap list copy; serialise cost is off the event loop". But `list(_self._history)` reads `_history` from the worker thread; CPython's GIL makes the snapshot atomic, but if a subsequent main-thread mutation happens between worker scheduling and snapshot, the snapshot can contain entries newer than the one being saved. Today the in-memory mutation at line 162 happens before scheduling, so snapshot ≥ that entry — fine. But if rollback or _load_history runs on the main thread before snapshot, the worker captures an inconsistent intermediate state.

**Fix:** snapshot at scheduling site (main thread, line 224 before `run_worker`), pass the snapshot list as a closure capture into `_write_fn`. Eliminates the thread crossing for reads.

### L-CMP-24 — `on_text_area_changed` re-detects file-drop via `detect_file_drop_text` after `_sanitizing` may have changed text

**Location:** `hermes_cli/tui/input/widget.py:937-953`

**Problem:** File-drop branch runs *before* sanitization (lines 937-953 precede 955+). If `_sanitize_input_text` would strip CR or control chars from the dropped path, the detection runs on the raw (potentially CRLF-suffixed) text. `detect_file_drop_text` likely handles trailing whitespace, but the order is fragile.

**Fix:** explicitly sanitize the candidate string at line 938 before detection: `raw_text_for_drop = _sanitize_input_text(self.text).strip()`.

### L-CMP-25 — `fuzzy_rank` does not surface ties' total count to caller; UI cannot show "X equally-good matches"

**Location:** `hermes_cli/tui/fuzzy.py:31-70`

**Problem:** Tied scores are sorted alphabetically by display (line 69), and only `limit` candidates returned. A user wanting to know "all 5 of these match equally" gets no signal. P0-F badge (completion_list.py:351) shows `n - visible` extras but not score distribution.

**Fix:** optional out-of-band: add `tie_count` field to top result.  Low priority — UX-only.

### L-CMP-26 — `_HISTORY_FILE` path resolution does not handle `HERMES_HOME` containing `~`

**Location:** `hermes_cli/tui/input/_constants.py:9`

**Problem:** `Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))`. If `HERMES_HOME=~/.custom` is set, the literal `~` is not expanded — Path treats it as a relative dir name.

**Fix:** `Path(os.path.expanduser(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))))`.

### L-CMP-27 — `_on_key` enter-with-overlay path checks `is_exact_slash` against `_slash_commands` but case-sensitivity unenforced

**Location:** `hermes_cli/tui/input/widget.py:727`

**Problem:** `is_exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])`. `_slash_commands` is normalised lowercase (set_slash_commands line 274). `raw` is user input, not normalised. `/Undo` typed exact-matches nothing in normalised set, so `is_exact_slash` is False → accept fires the first completion, which is `/undo`. User intent ambiguous: did they mean to submit `/Undo` (which is what /handle_tui_command normalises) or accept the completion? Today it accepts the completion — fine, but the check itself is silently broken.

**Fix:** `_normalize_slash_key(raw) in self._slash_commands`.

### L-CMP-28 — Comment on `_on_paste` at widget.py:894 says "drag parse failed — fallback to plain text paste; logged above" but the log is INSIDE the except, not above

**Location:** `hermes_cli/tui/input/widget.py:894-895`

**Problem:** Misleading comment; reader looks "above" for log statement that's inside the block.

**Fix:** comment wording "logged below" or restructure.

---

# End of partial audit.
Coverage: 4 HIGH · 15 MEDIUM · 28 LOW = 47 issues across composer surface.
All findings verified against HEAD `fc7975c38`; line numbers stable as of audit time.
