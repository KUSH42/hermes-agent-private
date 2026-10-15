# Hermes TUI — Audit 3: Input & Completion Experience

**Date:** 2026-04-24
**Branch:** feat/textual-migration
**Scope:** HermesInput (widget + mixins), CompletionOverlay, VirtualCompletionList, InputLegendBar, rev-search / history / ghost text / path+slash completion
**Question:** *Is submitting a prompt, navigating history, and using completions as frictionless as a well-designed terminal tool?*

---

## Verdict

Input surface is **capable but inconsistent with its own documentation**. Core plumbing is solid (debounced path walker, virtualized list, dedup history, class-toggled overlay preserving state), but the user-visible contracts — what the legend says, what the placeholder promises, what a key is bound to — diverge from the implementation in several load-bearing places (Esc-to-clear-error only works on empty input, rev-search legend advertises ↑↓ cycling it does not own, ghost-text legend advertises `→=accept` that is never bound). Top strength: completion overlay's class-driven show/hide preserves scroll/highlight across rapid dismiss-reshow cycles and the empty-state auto-close (1.5 s) is exactly right. Top weakness: mode transitions silently create stale UI — bash-mode hint is pinned for 30 s via `_flash_hint`, rev-search `↑↓` keybinding doesn't match the legend, and a mid-string Tab silently dismisses the overlay with no feedback.

---

## Issues

### P0 — Critical

**[I1] Rev-search `↑↓ cycle` advertised in legend but not bound**
- What: `InputLegendBar.LEGENDS["rev_search"]` promises `↑↓=cycle` (input_legend_bar.py:30). In rev-search mode, pressing ↑/↓ routes to `action_history_prev` / `action_history_next` (widget.py:392-446), which walks `_history_idx` as normal history nav — not `_rev_match_idx` nor the query match set. Only Ctrl+R cycles matches (by re-invoking `action_rev_search` which decrements `_rev_idx`).
- Why it matters: Legend is an explicit promise. Pressing ↑ in rev-search exits the user from their match walk and dumps them into generic history, with no way to get back to the search position.
- Suggested fix: In `widget._on_key`, when `self._rev_mode` is True, route `up`/`down` to `_rev_search_find(direction=-1/+1)` (already implemented in _history.py:203 but unused). Alternatively, drop `↑↓=cycle` from the legend and advertise `Ctrl+R=next match` (which is what actually cycles).

**[I2] "Esc to clear" error placeholder only works on empty input**
- What: `_refresh_placeholder` renders `⚠ {snippet}… · Esc to clear` whenever `error_state` is set (widget.py:192). In `_on_key`, Esc clears the error only when `self.text.strip()` is empty (widget.py:357). If the user has typed anything, Esc falls through to overlay-dismiss / app-level handlers — the error stays, but the placeholder is covered by the typed text so the user never sees the lie.
- Why it matters: The promise is unconditional; the behavior is conditional. If the user types while an error is active (e.g. retrying a failed command), Esc has no effect on the error, which contradicts the only hint the UI gave.
- Suggested fix: In the Esc branch (widget.py:354), clear `error_state` unconditionally when set, then fall through to the existing dismiss/abort chain. Alternatively, keep the guard but update the placeholder text to `⚠ {snippet}… · Esc (empty input) clears` — though fixing the behavior is cleaner.

**[I3] Bash-mode hint pinned for 30 seconds creates stale HintBar**
- What: `_sync_bash_mode_ui(True)` calls `self.app._flash_hint("bash · Enter: run · Ctrl+C clear", 30.0)` (widget.py:637). 30 s is effectively a sticky banner. If the user backspaces the `!`, the code does call `feedback.cancel("hint-bar")` (widget.py:639) — but the bash-mode hint overwrites whatever else was in HintBar (e.g. the streaming-phase hint from Audit 1 S0-E) and doesn't restore it on exit. Interaction with InputLegendBar means the user now has *two* sources showing bash affordances (legend strip AND HintBar), both saying roughly the same thing with different wording.
- Why it matters: Two affordance surfaces disagreeing in wording is visual noise ("Ctrl+C clear" in HintBar vs "Ctrl+C=clear" in legend) and 30 s is long enough that the user forgets why it's there. HintBar semantics are supposed to be "context-sensitive for ~5 s"; 30 s is a banner.
- Suggested fix: Drop the `_flash_hint` call entirely — InputLegendBar already owns this exact affordance set. The legend strip is the correct surface for mode-persistent hints; HintBar is for transient feedback. Keep the `feedback.cancel("hint-bar")` in the exit path as a safety belt.

### P1 — Important

**[I4] Mid-string Tab silently dismisses the overlay instead of accepting**
- What: `action_accept_autocomplete` guards with `if self.cursor_position < len(self.value): self._hide_completion_overlay(); return` (widget/_autocomplete.py:159-161). User typed `@foo<Tab>bar`, moved cursor back before `bar`, hit Tab to accept — overlay closes with no insertion, no flash, no explanation.
- Why it matters: The completion overlay was visible and a candidate was highlighted. Tab did nothing visible except dismiss. Users will assume Tab is broken.
- Suggested fix: Either (a) allow mid-string accept using the overlay's trigger span (`trig.start`/`trig.end`) so the insertion replaces only the fragment; or (b) flash-hint `"Tab accept only at end of line"` on the silent-dismiss branch. Option (a) is correct — `_accept_autocomplete` already computes the replacement range via `trig.start`.

**[I5] Two draft-stash mechanisms with divergent semantics**
- What: `_history_draft: str` (widget.py:103) and `_draft_stash: str | None` (widget.py:128). `_draft_stash` is saved explicitly via `save_draft_stash()` at history_idx==-1 (widget.py:212); `_history_draft` is set inside `action_history_prev` only if `_draft_stash is None` (widget.py:575-576). `action_history_next` falls through to `_history_draft` only when `_draft_stash is None` (widget.py:598-602). Text-change watcher invalidates `_draft_stash` if text diverges but never invalidates `_history_draft`.
- Why it matters: Two overlapping fields maintaining the same invariant with different watchers → drift. Observable symptom: user arrows up (draft stashed), edits the recalled entry (invalidates `_draft_stash`), arrows past end (now falls back to `_history_draft` which is stale text from the *original* up-arrow moment). User sees their earlier draft, not what they think they had.
- Suggested fix: Delete `_history_draft`; keep only `_draft_stash` with the TextArea.Changed invalidation. Fold `action_history_prev` branch into `save_draft_stash()` so there is one write path.

**[I6] InputLegendBar "ghost" legend exists but is never shown; `→=accept` not bound**
- What: `LEGENDS["ghost"] = "suggestion · Tab=accept · →=accept"` (input_legend_bar.py:33). `grep -r "show_legend(\"ghost\""` returns nothing — dead key. Also, right-arrow is never bound to accept-suggestion: TextArea default moves cursor, and the TextArea.suggestion ghost-text mechanism uses `action_cursor_right` internally which does accept the suggestion when the cursor is at the end — but this is a Textual-internal contract, undocumented to the user.
- Why it matters: (a) dead legend entry is dead code; (b) if the intent was to surface the ghost-text affordance, it never actually happens, so users never learn Tab or → accepts the suggestion. Ghost text appears silently and is dismissed by any edit, leaving users wondering what the dim text was.
- Suggested fix: Either (a) wire `update_suggestion` → if `self.suggestion`: `show_legend("ghost")`; if empty and was "ghost": `hide_legend()`; or (b) delete the dead entry and rely on discovery. Recommend (a); it's a two-line change and the current silence is an affordance failure.

**[I7] Ghost text fires on 1-character input — noise**
- What: `update_suggestion` (_history.py:291) has no minimum-length guard. Typing a single `/` or `l` matches the most-recent history entry starting with that char and renders the entire rest as ghost text. For a typical first char of a slash command (`/`), the ghost is the last-used slash command, which is distracting when the user is about to pick a different one via the completion overlay.
- Why it matters: Ghost text competes visually with the completion overlay (which also opens at 1 char) and the cursor. The first char of typing is the moment the user least wants a prediction.
- Suggested fix: Add `if len(current) < 2: self.suggestion = ""; return` at the top of `update_suggestion`. Preserves ghost for meaningful prefixes; quiets it during initial typing.

**[I8] `action_rev_search` primary search uses `startswith`; `_rev_search_find` helper uses `in` — inconsistent with bash**
- What: `action_rev_search` line 139: `if self._history[idx].startswith(query)`. `_rev_search_find` line 216: `if query in self._history[idx]`. Bash/readline Ctrl+R uses substring. The `startswith` path is the one actually invoked on first Ctrl+R and on re-Ctrl+R cycling. The `in` helper exists but is orphaned (no caller in the tree I read).
- Why it matters: Diverges from the bash mental model explicitly invoked by the feature name ("rev-search"). User types `foo` expecting to find any entry containing `foo`; only prefix matches surface.
- Suggested fix: Change line 139 to `if query in self._history[idx]` and delete `_rev_search_find` (or make it the single source of truth and call it from `action_rev_search`).

**[I9] Locked state's visual-only signal is nearly invisible when there is a draft**
- What: `_set_input_locked(True)` adds `--locked` class and sets placeholder to `"running…  Ctrl+C to cancel"` (widget.py:189). Placeholder only renders when text is empty (TextArea contract). Caller separately sets `self.disabled=True` per the audit prompt. The `--locked` CSS class effect is whatever TCSS provides — if the skin doesn't style it prominently, there is no visible change when a draft is present.
- Why it matters: A user with unsubmitted text sees no lock indicator beyond maybe a cursor disappearing (if the caller set `disabled=True`). They try to type, nothing happens, no explanation.
- Suggested fix: Grep `.tcss` for `HermesInput.--locked` to confirm the class has a visible effect (dim color / border change). If weak, add a border-left accent color pulled from a dedicated `$input-locked` CSS var. Also: show the "running… Ctrl+C to cancel" string in InputLegendBar when locked (add `"locked"` key to LEGENDS), so the signal survives having text in the field.

**[I10] Enter-accepts-completion has a surprising exception for exact slash command**
- What: In `_on_key` Enter branch, `exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])` — if the user typed an exact slash command and the overlay is open on that same command, Enter submits instead of accepting (widget.py:335-339). Rationale: user typed the full command and meant to run it.
- Why it matters: Correct in the common case (user typed `/help` and presses Enter to run it). But: if the user arrowed DOWN in the overlay to a *different* highlighted candidate, Enter still submits the typed text, *not* the highlighted one. Highlighted ≠ submitted. Silent override.
- Suggested fix: Tighten the condition: `exact_slash and clist.highlighted in (-1, fragment_index)` — only bypass when the highlight matches the typed text. If the user moved the highlight, respect the highlight.

### P2 — Polish

**[I11] Placeholder default does not advertise `!` bash trigger**
- What: Default placeholder is `"Type a message  @file  /  commands"` (widget.py:87). `!` is not mentioned. Discoverability path is: user somewhere reads docs, or types `!` and notices the mode change.
- Why it matters: Low — but adding five chars surfaces a real feature.
- Suggested fix: `"Type a message  @file  /cmd  !shell"` or similar.

**[I12] Ctrl+Shift+Up/Down both reset `_input_height_override` to 3 — dead bindings**
- What: `_on_key` lines 408-428: both ctrl+shift+up and ctrl+shift+down execute identical code (set override to 3, sync, flash hint "Input height: 3"). Presumably one was intended to grow and the other shrink.
- Why it matters: Two keybindings that do nothing distinct. If this was ever functional, the flash hint "Input height: 3" is always 3 regardless of direction.
- Suggested fix: Either implement distinct behavior (Up: +1 up to max 6; Down: -1 down to min 1) or remove both bindings.

**[I13] Middle-click paste duplicates xclip logic in compat path**
- What: `on_click` (widget.py:141-175) handles middle-click. The "no app" fallback path at line 154-166 imports `hermes_cli.tui.input_widget as compat` and calls `compat.subprocess.run` synchronously. The happy path uses `safe_run` (async). Two code paths, one is the real one.
- Why it matters: Dead-ish compat path is testing scaffolding leaking into production. Maintenance burden.
- Suggested fix: Drop the `not has_app` branch — middle-click on an unmounted widget is not a real user scenario.

**[I14] `_suppress_autocomplete_once` is a single-flag race**
- What: Multiple call sites set `_suppress_autocomplete_once = True` before calling history nav (widget.py:396, 434, 567, 587). It is cleared in `_update_autocomplete` first branch (_autocomplete.py:32-34). Works for single-transition sequences; vulnerable if two transitions land in the same frame.
- Why it matters: Edge case. In practice Textual events serialize so it's fine. But it's brittle.
- Suggested fix: Convert to an explicit event-driven suppression: have `action_history_prev/next` set `_current_trigger` to a sentinel that `_update_autocomplete` recognizes and no-ops on. No extra flag.

**[I15] Empty-state auto-close (1.5s) cancellable only by new items, not by user typing**
- What: `_maybe_schedule_auto_close` fires `AutoDismiss` after 1.5 s if no items and not searching (completion_list.py:248-259). If the user is mid-type and the walker finishes with zero matches, the overlay closes in 1.5 s. If the user types another char in that window, the new trigger re-invokes `_show_path_completions` → sets `searching=True` → cancels the timer. Good. But if the user just *looks* at the screen without typing (e.g. debating whether the typo is theirs), the overlay vanishes.
- Why it matters: The vanish is fine for truly-empty state, but feels abrupt if the user was about to read the reason (e.g. `keep typing — 2+ chars`). 1.5 s is at the edge of readable.
- Suggested fix: Extend to 3 s when `empty_reason in {"too_short", "no_slash_match"}` (readable content), keep 1.5 s for pure `no_results`. Or cancel the timer on any keystroke regardless of whether a new trigger is created.

**[I16] `_flash_hint(f"{len} chars pasted")` on every paste**
- What: `_on_paste` fires `_flash_hint(f"{ICON_COPY}  {len(event.text)} chars pasted", 1.2)` on every paste (widget.py:478-481). Even for a 3-char paste.
- Why it matters: Friction for small pastes. Useful for large pastes to confirm the whole thing landed.
- Suggested fix: Gate on `len(event.text) > 80` (or whatever the input visible width is). Sub-visible pastes don't need confirmation.

**[I17] Chevron glyph swap (`❯` → `$`) is a color+shape change but the change is easy to miss**
- What: `_chevron_label = "❯ "` default; bash mode swaps to `"$ "` via `query_one("#input-chevron").update()` (widget.py:632). The swap is a distinct glyph, but no color change is specified here — depends on the skin.
- Why it matters: The chevron is the dedicated mode indicator but its change is subtle. Rev-search and completion modes don't swap the chevron at all — they rely on placeholder / legend.
- Suggested fix: Extend chevron swap to all four modes (normal/bash/rev-search/completion), each with distinct glyph+color. Rev-search: `` (reverse), completion: `⟳`. Makes the chevron a real mode indicator instead of a bash-only flag.

---

## Themes

- **T1 — Legend ↔ binding drift** (I1, I6): What InputLegendBar advertises is not always bound. Every legend entry needs a bound key and a code path.
- **T2 — Two-surface affordance duplication** (I3, I17): Bash-mode signal is on chevron, placeholder, legend, and HintBar. Pick one primary surface per mode.
- **T3 — Silent failures** (I2, I4, I10): Esc-error, mid-string Tab, highlighted-override-by-typed-text — all silently do nothing or something wrong. Every dismiss/no-op needs a flash hint or a behavior change.
- **T4 — Divergent duplicate state** (I5, I8): Two draft fields, two rev-search helpers. Pick one source of truth per concept.
- **T5 — Aggressive defaults** (I7, I16): Ghost text on 1 char, paste flash on 3 chars. Predictions and confirmations should have thresholds.
- **T6 — Mode-indicator asymmetry** (I9, I17): Locked state relies on a CSS class alone; mode indicator (chevron) only swaps for bash. Every mode should have a consistent indicator set.
- **T7 — Dead / redundant code** (I6 legend, I12 keybinds, I13 compat path, I14 flag): Tech debt hiding behind feature-looking names.

---

## Quick Wins (< 1 day each)

- **I1** — Route ↑↓ in rev-search to `_rev_search_find` (wire the already-written helper). ~20 LOC.
- **I2** — Remove the empty-text guard on Esc-clears-error. 1-line change.
- **I3** — Delete the 30 s `_flash_hint` call in `_sync_bash_mode_ui`; legend already owns the hint. 2-line change.
- **I6** — Wire `show_legend("ghost")` in `update_suggestion` based on `self.suggestion` non-empty. ~4 LOC, covers both on/off.
- **I7** — Add `if len(current) < 2: return` guard at top of `update_suggestion`. 1-line change.
- **I8** — Change `startswith` → `in` at `_history.py:139`; delete orphaned `_rev_search_find`. ~5 LOC.
- **I11** — Append `!shell` to default placeholder.
- **I12** — Delete the two dead ctrl+shift+up/down branches or make them ±1.
- **I16** — Gate paste-flash on `len(event.text) > 80`.

## Bigger Bets (architectural / multi-day)

- **I4 + I10** — Overhaul `action_accept_autocomplete` to operate on the trigger span rather than cursor-end. Fixes mid-string accept; fixes highlight-vs-typed disambiguation; removes the `exact_slash` special case entirely. ~1-2 days with tests across all three candidate kinds (PathCandidate / SlashCandidate / subcommand). Requires updating all the `_accept_autocomplete` branches uniformly and adding an explicit "accept highlighted vs accept typed" decision.
- **I5** — Unify `_history_draft` and `_draft_stash` into one field with a single invalidation watcher on TextArea.Changed. Requires rewriting `action_history_prev` and `action_history_next` draft paths and updating any tests that assert on the two separate fields. ~1 day.
- **I9 + I17** — Define a first-class input-mode enum (`InputMode.NORMAL / BASH / REV_SEARCH / COMPLETION / LOCKED`), route chevron glyph, placeholder priority, legend visibility, and CSS class from the enum. Eliminates the current bag of booleans (`_rev_mode`, `--bash-mode` class, `disabled`, `error_state`). ~2-3 days but replaces a pile of fragile couplings with one state machine that `watch_mode` observes.
- **T3 silent-failure audit** — Instrument every `return` inside `_on_key` and the mixins with either a visible effect or a trace log. Either the code does something or it tells the user it's not going to. ~1-2 days to scan + wire.
