# Input / History / Completion UX Audit — 2026-04-23

## Executive summary

The input triangle is feature-rich and internally consistent: history divergence reset, @file walker, slash fuzzy-match, rev-search, and bash passthrough all compose without obvious correctness bugs, and the test surface (69 + cross-session) is unusually thorough. The biggest risk is **mode legibility**, not functionality — rev-search, bash mode, completion overlay, and ghost text form four overlapping states whose affordances and exit keys are inconsistent, and a new user has no in-UI discovery path to Ctrl+R or ! prefix. Enter-in-rev-search silently submits the edited value (not the match), which is a real footgun once users learn rev-search from bash. The error-aware placeholder promised in spec E (`"Error: … Esc to clear"`) is not actually wired, and there is no Ctrl+U analog for killing input. Visual hierarchy of the chevron (single-character color change) is the *only* signal for bash mode after the 30 s flash decays, which is too quiet for a mode that shells out.

---

## Issues

### [A-1] Rev-search Enter submits the edited value, not the match — P0
**What:** In bash/zsh rev-search, Enter accepts the match and runs it. Here, Enter always calls `action_submit()` regardless of `_rev_mode`. The user must press Escape first (which `_exit_rev_search(accept=True)` handles correctly) and then Enter — two keystrokes where muscle memory says one.
**Why it matters:** Anyone coming from bash will press Enter, submit their partial query, and be confused why it ran a non-command. For `!cmd` in rev-search this is worse — the query may itself be a valid shell fragment that runs.
**Evidence:** `_history.py:80` rev-search entry; `widget.py:243` Enter handler has no `_rev_mode` branch; `_history.py:118` only Escape path.
**Recommended fix:** In the Enter handler, if `_rev_mode`: commit the match via `_exit_rev_search(accept=True)` first, *then* submit. Mirrors bash semantics exactly.

### [A-2] Arrow-up from partially-typed input loses the draft silently if divergence detection misfires — P1
**What:** `on_text_area_changed` (widget.py:390–398) resets `_history_idx=-1` when `text != hist[idx]`. When `_history_idx==-1` and the user presses Up, `action_history_prev` saves the draft (widget.py:463–470). This is correct for keystrokes, but programmatic `.value = ...` assignments (edit_cmd, retry, paste-from-history via overlay) go through the same text-changed path and may race the idx-save.
**Why it matters:** `HistorySearchOverlay` accept sets `inp.value` from the match; if the user then presses Up expecting their *pre-overlay* draft, they get the history entry before the match.
**Evidence:** `widget.py:390–398` divergence logic; `widget.py:463–470` draft save conditional on `_history_idx == -1`.
**Recommended fix:** Add a `_draft_stash` set explicitly by overlays and programmatic setters. Up-arrow restores stash if present, else current behavior.

### [A-3] Slash commands in history pollute Up-arrow for users who use both — P2
**What:** `_save_to_history` stores all submissions including `/commands` and `!cmd`. A power user who sends `/model`, `/reasoning`, and a prompt in sequence must press Up three times to get back to their last *prompt*.
**Why it matters:** Prompts and commands are mentally different — prompts are iteration fodder; commands are one-shot. Mixing them double-taxes Up arrow.
**Evidence:** `_history.py:43–54` no filtering; `test_history_session_ux.py:1011–1020` confirms this is intentional.
**Recommended fix:** Keep the unified store (search still needs commands), but expose Alt+Up / Alt+Down as "prev/next prompt, skip commands". Plain Up stays as-is so current muscle memory survives.

### [B-1] Empty-reason strings are terse to the point of unhelpfulness — P1
**What:** `"  no results"`, `"  keep typing…"` (completion_list.py:44–49). `too_short` says "keep typing" without saying *how many more chars* or *what kind*. `no_slash_match` doesn't hint at `/help`.
**Why it matters:** A new user at the slash menu with one typo has no feedback on which character was wrong or how to recover.
**Recommended fix:** `too_short` → `"  type 2+ chars to match"`. `no_slash_match` → `"  no match — /help for list"`. `path_not_found` → `"  no such path — try @ alone"`.

### [B-2] Completion overlay dismissal contract is inconsistent across Escape / Enter / Tab — P1
**What:** Escape dismisses (widget.py:256–277 priority chain). Tab accepts highlighted item. Enter — when overlay is visible — submits the whole input, not the highlighted completion. Users expect "Enter = accept visible selection" from every IDE/shell completion since forever.
**Why it matters:** The most visible affordance (a highlighted item) does not respond to the most common accept key.
**Evidence:** `widget.py:243` Enter path has no overlay-visible branch; `_autocomplete.py:141–193` Tab-only accept.
**Recommended fix:** If completion overlay has a highlighted item and user presses Enter, accept the item and continue editing (don't submit). Require a second Enter to send. This is the IntelliJ / fish / zsh-autosuggest pattern.

### [B-3] `@file` vs `/command` vs ghost text tiers have no visual family resemblance — P2
**What:** Completion overlay, inline ghost text (autosuggest), and rev-search match display are three different rendering systems. A user cannot tell at a glance which tier of suggestion they are looking at.
**Why it matters:** Coherence = learnability. If all three used a shared accent color and shared "accept key" legend, the input triangle would feel like one feature.
**Recommended fix:** Add a 1-row legend strip above the input (hideable) showing current mode: `@file · Tab=accept · Esc=cancel` vs `rev-search · Esc=accept · Ctrl+G=abort`.

### [C-1] Bash-mode chevron color is the sole persistent indicator and is too subtle — P0
**What:** After the 30-second flash decays, only the chevron glyph color shift (`$chevron-shell = #A8D46E`, hermes.tcss:280) signals that Enter will shell out. On a busy terminal this is one green character on a colored background.
**Why it matters:** Accidentally submitting `!rm -rf …` because the user forgot they were still in bash mode is a destructive-action class of bug. One-character indicators are not load-bearing UI.
**Evidence:** `widget.py:428–432` mode detection; hermes.tcss:280 chevron color.
**Recommended fix:** (a) change the full input border color or add a persistent `shell` tag in the placeholder/hint area while `--bash-mode` is active; (b) show `$` as the chevron glyph instead of the normal one; (c) require confirmation for destructive-looking shell commands (rm, dd, mkfs, sudo) — the bash spec likely covers this, worth verifying.

### [C-2] Ctrl+C in bash mode routes like agent cancel, not like terminal SIGINT — P1
**What:** Ctrl+C is handled at app level; widget.py bubbles keys not explicitly caught. A user pressing Ctrl+C *while still typing* a `!cmd` expects the input to clear (terminal muscle memory), not for the agent/app to act.
**Why it matters:** Once the user thinks of `!` as "terminal", every terminal convention becomes a spec surface. Half-compliance is worse than no compliance.
**Recommended fix:** When `_is_bash` and input has text and no command is running, Ctrl+C = clear input + exit bash mode. When a `!cmd` is actively executing, Ctrl+C = SIGINT the child (per bash passthrough spec). Document the state machine.

### [D-1] Ghost text + rev-search can coexist visually — P1
**What:** `update_suggestion` (_history.py:229–249) has no guard for `_rev_mode`. Rev-search overwrites `.value` so in practice the ghost text source is usually empty, but entering rev-search with a short prefix that matches the autosuggest could briefly show both.
**Why it matters:** Two different "what if you committed this?" suggestions visible at once is mode confusion.
**Recommended fix:** Add `if self._rev_mode: return` at the top of `update_suggestion`. Symmetrically, clear `_suggestion` when entering rev-search.

### [D-2] `@file` completion inside `!cmd` — undefined whether it should work — P2
**What:** Path completion triggers on `@` regardless of bash mode. Shell users who type `!cat @fi...` may want path completion; purists say `!cmd` should be verbatim shell input and `@` should be literal.
**Why it matters:** Either choice is defensible; the current "works accidentally" state is the worst (surprises both camps).
**Evidence:** `_autocomplete.py:39–72` context detection has no bash-mode gate.
**Recommended fix:** Decide and document. Recommendation: keep `@file` working in bash mode — it's genuinely useful (`!cat @README.md` → expands path). But don't expand `/` as slash-commands in bash mode; a slash mid-command is a path separator there.

### [E-1] Spec E error-aware placeholder ("Error: … Esc to clear") is not implemented — P1
**What:** The current default placeholder is `"Type a message  @file  /  commands"` (widget.py:80). There is no error-state placeholder, and Escape does not clear input text — Escape only dismisses overlays (widget.py:256–277). The spec referenced in memory (`feedback_*` / input UX spec) implies an error-aware placeholder with Esc-to-clear; this is a gap.
**Why it matters:** When an agent error occurs, the user has no recoverable hint in the input itself; the hint bar flash decays.
**Recommended fix:** Add `error_state: reactive[str | None]`. When set, swap placeholder to `"⚠ {error} · Esc to clear"` and bind Esc (when input has error state AND no overlays AND no text) → clear error state. Coordinate with `FeedbackService` so error presentation is unified.

### [E-2] `safe_write_file` history-save failure is silently swallowed — P1
**What:** `_save_to_history` (_history.py:56–62) appends to the in-memory list and calls `safe_write_file`. If the write fails (disk full, permission flip), the in-memory state diverges from disk; next session loses the tail.
**Why it matters:** Data loss without signal. Users who depend on history across sessions (common) will be silently degraded.
**Recommended fix:** On write failure, surface a one-time toast via the FeedbackService ("history write failed — recent entries won't persist") and log. Don't spam per-save; debounce.

### [E-3] Locked-input (agent running) has no positive indicator, only absence of cursor — P2
**What:** `widget.py:225–226` blocks printable keys when disabled. No additional CSS class or placeholder swap.
**Why it matters:** A user typing during a long run sees their keys go nowhere. Telling them "input locked — agent running, Ctrl+C to cancel" in the placeholder is trivial and friendly.
**Recommended fix:** Swap placeholder while disabled: `"running… Ctrl+C to cancel"`. Add a `.--locked` class for a dimmed border.

### [F-1] No Ctrl+U / kill-line binding — P1
**What:** No `action_clear` / Ctrl+U binding in `HermesInput.BINDINGS` (widget.py:52–56). Clearing a long draft requires select-all (Ctrl+Shift+A) + delete.
**Why it matters:** Ctrl+U is readline's universal "kill to start of line". Its absence is noticed by any terminal user.
**Recommended fix:** Bind `ctrl+u` → delete-to-line-start. Optionally bind `ctrl+k` → delete-to-line-end. Both are readline standards and neither conflicts with anything in the current map.

### [F-2] Ctrl+Shift+A (select-all) is non-standard; most UIs use Ctrl+A — P2
**What:** `widget.py:52` binds `ctrl+shift+a` to select-all. Textual's default for Ctrl+A is "move to line start" (readline), so the shift was added deliberately. But users who don't know this pay a discovery cost.
**Why it matters:** Keybind ergonomics survey should prefer *either* readline *or* GUI conventions, not a mix. Current mix = worst of both.
**Recommended fix:** Document in `/help`. Consider a `keymap_profile` setting (`readline` vs `gui`) that swaps Ctrl+A semantics. Lower priority than Ctrl+U.

### [F-3] Tab semantics diverge between "no overlay" and "overlay visible" without a visible cue — P2
**What:** Tab accepts ghost text when no overlay is visible, or accepts highlighted completion when overlay is visible (_autocomplete.py:141–193). Same key, different contexts. Correct, but invisible.
**Why it matters:** When the overlay appears, users who learned Tab=ghost-accept may not realize Tab now targets the overlay.
**Recommended fix:** Legend strip (see B-3) shows the right Tab contract per mode. Low-effort fix, wide payoff.

### [F-4] No visual bail-out key displayed for rev-search — P1
**What:** Rev-search has no "Ctrl+G to abort without accepting" equivalent. Escape is the accept path. Users coming from bash expect Ctrl+G = abort-restore-original and Enter = accept-execute.
**Why it matters:** Deviating from a strong prior (bash Ctrl+R semantics) without documenting it guarantees misuse.
**Recommended fix:** Add Ctrl+G binding → `_exit_rev_search(accept=False)` (restore pre-search value). Show a 1-line legend while `_rev_mode` is active.

---

## What's working well

- **Divergence-based `_history_idx` reset** (widget.py:390–398) is the right design — simpler than explicit clear-on-key and survives paste.
- **Narrow-mode degradation** (resize_utils.py:9, completion_overlay.py:118–129 CSS) is implemented cleanly and at the right threshold (80 cols). Intentional & correct.
- **Rev-search as a separate mode with `_exit_rev_mode(accept=…)`** is architecturally cleaner than trying to overload Up-arrow. Correct separation.
- **Bash chevron color + 30s flash** is a thoughtful two-channel onboarding: the flash teaches, the color remembers. Needs reinforcement (C-1), but the pattern is right.
- **Test coverage** (69 + cross-session) is the best in this codebase. Contracts are explicit.
- **Escape priority chain** (widget.py:256–277) rev-search > HistorySearch > Completion > app is exactly the right nesting order. Don't change it.

---

## Open questions for the team

1. **Enter-in-rev-search** (A-1): any objection to bash-semantics fix? It's a P0 in my read but it's also a break of current contract for anyone who learned the two-step accept.
2. **Slash commands in history** (A-3): was the decision to save them deliberate for FTS search coverage, or default-accepted? If the former, the Alt+Up skip-commands fix addresses both needs.
3. **`@file` inside `!cmd`** (D-2): what's the intended semantics? The bash passthrough spec should answer this but I didn't find a definitive statement.
4. **Destructive shell commands in bash mode**: is there already a confirmation layer for `!rm`, `!sudo`, etc., or is `--bash-mode` the whole safety story? If latter, C-1 should include a confirm step.
5. **Keymap profile** (F-2): does the project have a stance on readline vs GUI defaults? Worth a one-liner in docs either way.
6. **`error_state` reactive** (E-1): is there already scaffolding in FeedbackService for this, or would it be a new surface?
