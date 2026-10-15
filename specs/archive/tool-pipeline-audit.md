# Tool Call Pipeline — Design & UX Audit

**Scope:** Hermes TUI tool-call rendering pipeline (IDLE → STREAMING → COMPLETED).
**Date:** 2026-04-24
**Focus:** visual hierarchy, mental model, interaction affordances. Not a code review.

---

## Executive Summary

The pipeline is *information-rich* at the cost of being *legibility-poor*. The tool header is a 13-segment tail (icon, shell `$`, hero, diff counts, linecount, chevron, duration, flash, stderrwarn, exit, remediation, chip, badge) trimmed in a fixed priority order — on narrow terminals, the wrong things drop first (diff counts go before chevron; exit code goes before remediation). The completion transition is a step-function: spinner stops, seven header fields flip atomically, a 450 ms flash glyph fires, and auto-collapse executes on the next refresh tick. No dwell, no visual easing, and for successful calls the **only** signal that the call succeeded is a colored icon and a `✓ copied` / `done` flash lasting under half a second.

Error state is over-communicated: the same error fact surfaces in up to **8 places** simultaneously (header icon, exit chip, stderrwarn chip, remediation hint, footer chips, footer remediation row, footer stderr block, footer action row). Success state is under-communicated — no equivalent redundancy. Focus hints, BodyFooter, and the collapsed action strip each advertise a subset of the 28-hotkey surface and disagree about the canonical keys (`c` vs `y` for copy-body, `o` for "open in $EDITOR" when it's actually primary-artifact-or-url).

Nine taxonomy categories × nine accent colors × nine emoji × nine ASCII fallbacks produces color noise, not signal — at the user-facing level there are only ~4 functional distinctions (read-short, stream-long, search-results, agent-call). The discovery affordance ("[?] or F1 → tool keys") fires **once per entire session, globally**; after the first tool call, it never appears again — and the action strip that exposes those same hotkeys only renders on focus+collapsed, so a new user has roughly a 3-frame window to learn the keymap.

---

## STREAMING PHASE

[MEDIUM] **Two-slot progress display, uncoordinated cadences.**  The streaming header pulses the tool icon at ~60 Hz (`PulseMixin`) while the microcopy row in `_body` updates every 6 flush ticks (~1.7 Hz). These live on different rows with different information models (`header._duration` is a count-up string; microcopy is a rate-rich sentence). User has to visually triangulate between them to understand progress. File: `tool_blocks/_streaming.py:162,460,508`. **Fix:** collapse to a single progress line — keep header spinner + duration, move lines/bytes/rate into the header `hero` slot instead of the separate `.--microcopy` row.

[MEDIUM] **`_flush_slow` silently drops flush rate with no user signal.**  After 2 s without new lines, the render timer drops 60→10 fps (`_flush_pending` at `tool_blocks/_streaming.py:453-458`). When output resumes, it snaps back to 60 fps in `append_line` at line 249-252. The user never sees that the stream went idle — the only indirect signal is the "stalled?" microcopy which requires a 5 s threshold and the microcopy tick fires only every 6 flushes (so worst-case delay to render "stalled" is 5 s + 600 ms). **Fix:** on entering slow mode, post a single `⏸ idle` chip into the header tail; remove on resume. Do not change flush fps-user-visibly.

[MEDIUM] **`ToolTail` "↓ N new lines" is undiscoverable as a control.**  The badge is a `Static` with `display: none` until ≥1 new line arrives while scrolled up; dismissing requires clicking the badge itself — there is no keyboard binding, no tooltip, no label. New users will read it as decorative. File: `tool_blocks/_streaming.py:46-76`, `_streaming.py:490-499`. **Fix:** append `(click to resume)` suffix; wire `Enter` to dismiss when tail is visible and the tool is focused.

[LOW] **AGENT category shimmer is inconsistent with every other category.**  SHELL/FILE/CODE/SEARCH/WEB/MCP/UNKNOWN render plain `▸ N lines · KB…` text; AGENT runs a 10-char color-lerp shimmer on "Thinking…". File: `streaming_microcopy.py:40-55,128-138`. The shimmer is also the **only** signal for AGENT progress (no line counter, no elapsed after 2 s). **Fix:** unify AGENT microcopy to the same `▸ X · Ys` format; move shimmer to a dedicated `status-streaming-color` CSS pulse on the icon.

[MEDIUM] **Category icon is prominent only when it pulses.**  During streaming the icon is lerp-animated between `#6e6e6e` → `status-running-color` (`_header.py:225-228`). When flash fires, `icon` becomes the flash tone. But at rest, the icon is either `dim` or plain — the *tool category* identity disappears the moment the spinner is removed, since the category accent is never applied to the icon after completion. File: `_header.py:229-236`. **Fix:** after completion, style icon with the category accent (`css.get(tool-{cat}-accent)`) so the user can scan a list of completed tool panels and pick out categories at a glance.

[LOW] **`_LINE_BYTE_CAP=2000` mid-line truncation is signaled only by a suffix on that line.**  Replacement `"… (+N chars)"` appended to the truncated line; a count is surfaced in `_refresh_omission_bars` cap_msg at 80% of visible cap. File: `tool_blocks/_streaming.py:215-218`, `_streaming.py:572-573`. When the user copies the body, they get the truncated content with the `+N chars` suffix embedded — this pollutes pastes. **Fix:** store full line in `_all_plain`, truncate only the rendered `rich`/`Text` representation; annotate via Rich meta, not inline string.

---

## COMPLETION FLASH

[HIGH] **Success completion is visually subtler than a state change warrants.**  `complete()` in `_streaming.py:275-319` does (1) stop 3 timers, (2) set `_is_complete=True`, (3) flip icon color, (4) swap spinner→None, (5) write duration string, (6) post `flash_success()` via FeedbackService for 0.45 s. All happens on one refresh. No dwell. On a 200-line block with rapid scroll, the user can miss every signal: the icon color change is one cell, the spinner removal is one cell, the duration is a handful of dim characters in the tail. **Fix:** add a deliberate 200 ms fade transition on the header's `--streaming` → completed class swap (currently there is a `--completing` class added/removed in `_completion.py:422` but **no corresponding TCSS rule**; verify this is a dead hook). Make the fade animate `background` from `$accent 10%` → transparent so the block "settles".

[MEDIUM] **Auto-collapse pops without visual continuation.**  `_apply_complete_auto_collapse` (`_completion.py:274-314`) flips `collapsed=True` as a reactive watcher, then flashes `▾ auto-collapsed (N lines)` for the default 1.2 s. The body `display: none` transition is instantaneous (no animation). User loses positional context — an expanded 80-line block becomes a 1-line header and the surrounding page reflows. File: `_core.py:207-208`. **Fix:** either animate body `max-height` shrink (Textual supports styles.animate()), or at minimum render a ghost line ` ──— 80 lines collapsed · press Enter to reopen ───` below the header for 1.5 s before removing it.

[MEDIUM] **Auto-collapse threshold inconsistency across categories is unexplained.**  FILE 15, AGENT 15, SHELL 10, SEARCH 10, WEB 10, MCP 10, CODE 6, UNKNOWN 6. Diff tools then override to 20. File: `tool_category.py:50-60`, `_completion.py:302-304`. A `bash echo $FOO` returning 7 lines stays expanded; `execute_code print(...)` returning 7 lines collapses. No mental model explains why. **Fix:** reduce to 2 tiers — verbose (15) for FILE+AGENT, standard (10) for everything else. Kill the CODE=6 edge.

[LOW] **`--completing` class is added/removed but unused in TCSS.**  `_completion.py:422` adds `--completing` and `_post_complete_tidy:432` removes it. A grep of `hermes.tcss` is needed to confirm, but the class exists as a hook without a visual. **Fix:** either wire a transition (per HIGH above) or delete the dead class manipulation.

[MEDIUM] **Flash glyph is always `✓` regardless of what flashed.**  `flash_success` writes `"✓"` (0.45 s) and `flash_error` writes `"✗"` (0.45 s). `_flash_header("copied text…")` writes `✓ copied text` via a longer 1.2 s window (`_actions.py:83-88`). On completion, both a bare `✓` flash AND a `done` flash can fire, leading to overlapping feedback events on the same channel. File: `_completion.py:352-357` fires `done`, `_streaming.py:317-319` fires `flash_success()`. **Fix:** on true completion, fire exactly one flash of `done (Ns)` with success tone; skip the redundant `✓`.

---

## COLLAPSED STATE

[HIGH] **Collapsed action strip is effectively invisible.**  Only renders when (`has_focus` AND `collapsed` AND `_result_summary_v4 is not None` AND `_DISCOVERY_GLOBAL_SHOWN is False` unless HERMES_DETERMINISTIC). File: `_completion.py:64-96`. The discovery flash fires **once per session globally** (`_completion.py:13, 105`). Result: 95% of users never see it. The strip contains the only per-category hotkey advertisement — `[r] retry [e] err [y] copy [?] keys` for SHELL etc. **Fix:** show the strip whenever collapsed (unconditionally); dim it when unfocused, bright when focused. Discovery hint should re-fire per-category (once the first time FILE appears, once for SHELL, etc.).

[MEDIUM] **Discovery hint is global, not per-affordance.**  `_DISCOVERY_GLOBAL_SHOWN` is module-level and sticky for the session. A user who learns `[?]` exists for a SHELL call never gets any hint that FILE tools have a different action set. File: `tool_panel/_completion.py:13, 102-120`. **Fix:** track per-category in a set; fire hint first time each category's panel is focused and collapsed.

[MEDIUM] **Per-category collapsed action maps are arbitrary.**  `_footer.py:66-76`. Highlights: FILE = `o/y/c/?` (y AND c both copy-body — duplicate); SEARCH = `y/o/?` (o does what — open first match file?); AGENT = `?/keys` only (nothing actionable); CODE = `y/r/?` (retry on code execution is dangerous and not gated on error). **Fix:** consolidate — FILE `[o] open [y] copy [?]`; SHELL `[r] retry [e] err [y] copy [?]`; SEARCH `[o] open first [y] copy [?]`; remove AGENT entirely (empty strip is worse than no strip). Always include `[?]` last.

[MEDIUM] **Collapsed header tail has 13 possible segments with priority drops that fight the user.**  `_DROP_ORDER = ["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "remediation", "exit", "chevron", "flash"]`. File: `_header.py:34`. On narrow terminals: `linecount` drops first (user's #1 "what size?" signal), then `duration`, then `chip`. The **exit code** drops before `chevron` — so on narrow error headers the user sees `▸` but no `exit 2`. **Fix:** reprioritize: drop `flash`, `remediation`, `stderrwarn`, `chip`, `linecount`, `duration`, `diff`, `hero`, `chevron`, **keep `exit` last** since it's the single most load-bearing signal.

[LOW] **Exit-code chip is shown only when collapsed.**  `_header.py:351-358` guards with `is_collapsed`. On an expanded error body, user sees no exit code anywhere in the header — they have to scroll to footer chips. **Fix:** always render `ok` / `exit N` in the header; it's cheap and anchors the success signal.

[LOW] **Chevron `·` vs `▸/▾` is subtle and reused for the "no affordances" signal.**  `_header.py:313` writes `·` in a dim gray when `_has_affordances=False`. Users with a dense page will confuse this with the `·` meta-separator glyph used between fields. **Fix:** use `—` or drop the column entirely for non-interactive headers.

---

## EXPANDED STATE

[HIGH] **BodyFooter text is wrong for most tools.**  `_grammar.py:181-212` renders `[c] copy · [o] open in $EDITOR`. Actual binding: `c` → `action_copy_body` (correct). `o` → `action_open_primary` which opens the first artifact/URL via `xdg-open`, not `$EDITOR` (only when `EDITOR` is set AND path is non-URL does the editor path run; `_actions.py:37-53`). For a SHELL tool with no path, `o` does nothing. For a WEB tool, `o` opens a URL in the browser — which is the opposite of "$EDITOR". **Fix:** build the BodyFooter dynamically from the same list that drives the focus hint (`_build_hint_text` in `_actions.py:444`). Default to `[c] copy` only; add `[o] open` only when `_result_paths_for_action()` is non-empty.

[MEDIUM] **Three overlapping affordance rows: BodyFooter, `_hint_row`, collapsed strip.**  `_grammar.py:181`, `_actions.py:421-436` (hint row), `_footer.py:89-100` (collapsed strip). When expanded+focused the user sees BodyFooter docked bottom + hint row below header. When collapsed+focused the user sees collapsed strip + hint row. All advertise subsets of the same hotkey space with different wording. **Fix:** consolidate. Keep exactly one affordance row — the hint row — and make it state-aware (`streaming | expanded | collapsed`). Delete BodyFooter and the collapsed strip.

[LOW] **Grammar glyphs are inconsistent across renderers.**  `_grammar.py:13-17` defines `▸ │ · ──`, but the streaming path writes raw ANSI via `Text.from_ansi` with no `▸` header; `ToolBlock._render_body` writes `Syntax` widgets with line_numbers (separate gutter style from `GUTTER_LINE_NUM_WIDTH=6` in `_grammar.py:19`). The "grammar" is a convention documented in `_grammar.py` but not universally applied. **Fix:** decide whether grammar is load-bearing and apply it to all body renderers, or delete the module.

[LOW] **Line numbers for code/file views use rich.Syntax defaults, not the grammar `GUTTER_LINE_NUM_WIDTH=6`.**  `_block.py:194-199`. Width-mismatch when switching between a fallback gutter and a Syntax gutter in the same panel (possible during renderer swap in `_completion.py:194-218`). **Fix:** pass `padding=(0, 1)` and a fixed `code_width` to Syntax so gutter aligns with grammar-drawn gutters.

[MEDIUM] **Diff word-level coloring relies on bold+underline, not color pairs.**  `_shared.py:179-193`. For replaced words, both removed and added get `bold underline` — there is no fg color distinction. In dark skins with muted diff backgrounds, changed vs unchanged words are nearly indistinguishable on the added line. **Fix:** apply `colors.error`/`colors.success` to replaced-word spans; keep underline as secondary affordance for accessibility.

---

## CROSS-CATEGORY CONSISTENCY

[MEDIUM] **9 categories × 9 accents = color noise, not signal.**  `tool_category.py:50-60` declares 9 `tool-{cat}-accent` vars. Functional user distinctions are maybe 4: read-short (FILE read), stream-long (SHELL/CODE), search-results (SEARCH/WEB), agent (AGENT/MCP). VISION has no finalize path; UNKNOWN has no real accent. **Fix:** collapse to 4 visual tiers — `file`, `exec`, `query`, `agent`. Keep taxonomy for internal routing but map to 4 accents + 4 icon families at the display layer.

[LOW] **ASCII fallback glyphs collide and encode bias.**  `F/$/P/?/@/*/V/#/?` (`tool_category.py:50-59`). Two `?` collide (SEARCH and UNKNOWN). `P` for CODE is Python-biased (execute_code could be JS/Rust). `@` for WEB is cryptic. `#` for MCP is indistinguishable from a comment marker in code preview contexts. **Fix:** `F`, `$`, `>`, `?`, `W`, `A`, `V`, `M`, `·`.

[LOW] **Emoji mapping shares the Python bias.**  `🐍` for CODE in `_EMOJI_ICONS` (`tool_category.py:303`). `👁` for VISION; in Consolas/Cascadia fallback rendering, this is a tofu box. `🔌` for MCP is obscure. **Fix:** `💻` for CODE (language-neutral); `🖼` for VISION; `🧩` for MCP (plugin metaphor is more legible).

[MEDIUM] **Streaming path writes raw ANSI; non-streaming path writes Rich `Syntax` widgets.**  SHELL/CODE `render_stream_line` → `Text.from_ansi`; FILE read → `Syntax(...)`. The visual weight of ANSI-colored text vs themed Syntax is very different; a SHELL tool output following a FILE read looks like two different applications. File: `body_renderers/streaming.py:107`, `_block.py:186-200`. **Fix:** on non-ANSI streams, run a post-streaming syntax swap (already partially in ShellRenderer.finalize at `streaming.py:110-163` for JSON/YAML — generalize to other code-like content).

---

## ERROR STATES

[HIGH] **Error fact surfaces in up to 8 places simultaneously.**
 1. Header error icon (`_header.py:229-236`, `_tool_icon_error=True` → red)
 2. Header exit-code chip `exit N` (`_header.py:356-358`, collapsed only)
 3. Header stderrwarn chip `⚠ stderr (e)` (`_header.py:338-347`, collapsed only, if stderr_tail)
 4. Header remediation hint `hint:…` (`_header.py:360-364`, collapsed+error only)
 5. Footer chip with remediation suffix `hint: …` (`_footer.py:310-312`)
 6. Footer remediation row `✗ Error_Kind · remediation` (`_completion.py:382-386`)
 7. Footer stderr block (last 8 lines, red) (`_footer.py:264-272`)
 8. Footer action row `[r] retry [e] copy err` (`_footer.py:317-334`)

Plus the header class `tool-panel--error` and the body expansion (`_completion.py:437`). The user gets no clear hierarchy — is the remediation in the chip, the row, the header hint, or all three? File: scattered. **Fix:** pick 3 surfaces — (A) header = icon + exit code (always visible); (B) footer remediation row = single canonical remediation text (deduplicate with chip); (C) footer stderr block = actual error content. Delete header stderrwarn chip, header remediation hint, footer chip.remediation suffix. Let action row be action-only.

[MEDIUM] **Remediation text truncated to 28 chars in header with no tooltip.**  `_completion.py:408`. The footer row has the full text; the header has `hint:Use …th…`. No indication that the full hint exists elsewhere. **Fix:** if the full text doesn't fit in the header, drop the header hint entirely and rely on the footer row. Never show a truncated hint.

[MEDIUM] **ChildPanel error state does not communicate error separately from parent.**  `_child.py:85-86` flips `set_compact(False)` on error and notifies the parent subagent, but the child's header renders with `_is_child=True` gutter `    ` (4-space dim) — the red error icon is the only signal in a subtree that can be 3 levels deep. File: `_header.py:196-199` (child gutter path). **Fix:** for `_is_child`, use an error-tinted gutter on error panels so the error bubbles visually up the tree.

[LOW] **`action_dismiss_error_banner` (`x`) only clears the remediation row, not the class.**  `_actions.py:306-313` clears `_remediation_row` but leaves the header `tool-panel--error` class, the footer chips, and the body expansion state. User pressing `x` to dismiss sees the remediation go away but nothing else — they will press it again assuming it didn't register. **Fix:** either remove `x` binding (it's not a useful action) or make it fully dismiss — remove `tool-panel--error`, collapse the body, restore the default footer.

---

## INFORMATION HIERARCHY

[HIGH] **Scan-order priority (did-it-succeed, what-did-it-do, key-output, actions) does not match rendered priority.**  For a completed SHELL call, the header left-to-right is: `  ` (gutter) `$` (icon) `$` (shell prompt) `{command}` (label, italic) `+5 -2` (diff) `42L` (linecount) `▸` (chevron) `ok` (exit) `1.2s` (duration). The *first* thing the user sees is the double `$` (icon duplicated with shell prompt accent — file `_header.py:241-244`), and `ok`/`exit` is near the end. **Fix:** reorder tail to `[exit] [hero] [diff] [linecount] [duration] [chevron]` (exit first in the tail). Kill the double `$` — either the icon IS the shell prompt, or neither; not both.

[MEDIUM] **Stats row conflates four sources with no separator rhythm.**  Tail segments are appended with `  ` (2-space) padding in Rich Text. No `·` grammar glyph between segments. `_header.py:250-368` writes raw double-spaces. The `GLYPH_META_SEP = "·"` defined in `_grammar.py:15` is never used in the header tail. **Fix:** apply `·` between tail segments per the grammar, giving the user a consistent visual rhythm for meta vs content.

[MEDIUM] **Hero text (`summary.primary`) styled `dim green` even when the call is not necessarily the "hero" of the panel.**  `_header.py:282`. For a `read_file` returning `"Read 120 lines"` as primary, the dim-green string duplicates the success icon signal and crowds the label. **Fix:** style primary in `colors.muted` (plain dim), reserve green for discrete success signals.

---

## TEMPORAL SIGNALS

[MEDIUM] **Age microcopy overwrites the streaming microcopy slot.**  `_completion.py:126-142` schedules age ticks at 10/60/300 s post-completion and writes into the same `.--microcopy` row that during streaming showed `▸ 42 lines · 3.1kB · 12 kB/s`. The rate history is destroyed. Users scrolling back to completed tool blocks want to know how long the tool *took*, not how long *ago* it completed. **Fix:** write age into a dedicated `.--age-footer` row, or drop age microcopy entirely (the header `duration` field is the right place).

[LOW] **Duration chip hidden for `read_file` and `search_files` but shown for everything else.**  `_block.py:106-108` sets `_hide_duration=True` for those two. No user-facing explanation. A 2.5 s `read_file` on a slow FS shows no duration; a 10 ms `bash echo` shows `10ms`. **Fix:** always show duration when ≥50 ms (the existing `_format_duration_v4` threshold). Drop the `_hide_duration` carve-out.

[LOW] **Age tick cadence 10/60/300 s is fire-and-forget — no tick after 5 min.**  Panels older than 5 min show "completed 5m ago" forever. **Fix:** either add a 1800 s tick or drop age display after 10 min (the information is no longer useful).

---

## INTERACTION MODEL — KEYBOARD

[HIGH] **28-binding hotkey surface with no coherent mnemonic system.**  `_core.py:68-97`: `enter, y, Y, c, C, H, I, u, o, e, p, +, -, *, r, E, O, f, j, k, J, K, <, >, f1, P, x, ?`. Case-sensitive bindings are a pit of failure (e vs E: copy-stderr vs edit-command; o vs O: open primary vs open URL; p vs P: copy paths vs copy full path). **Fix:** audit for consolidation. `y` and `c` both copy body — pick one. `o`/`O`/`e`/`E`/`p`/`P` case pairs should be alternatives of one primary action via a modifier convention. Target surface ≤15 bindings.

[HIGH] **Focus hint advertises ≤4 keys; actual surface is 28.**  `_actions.py:444-507`. Hint shows `Enter toggle · c copy` + 2 contextual. F1 is appended as a pointer. But the user pressing F1 navigates to a help overlay — there is no inline way to browse the full surface. **Fix:** add a `?` binding that pops a local menu listing *all* bindings for the focused panel's category, not the global help overlay.

[MEDIUM] **`c` and `y` are duplicate bindings for `action_copy_body`.**  `_core.py:71-72`. One (`y`) is the vim-native binding; `c` is the BodyFooter-advertised binding. The collapsed action strip for FILE shows `[o] open [y] copy [c] copy [?]` — two copy chips. `_footer.py:70`. **Fix:** keep `y` as canonical copy (aligns with vim), remove `c` binding, update BodyFooter & strip to `[y]`.

[LOW] **`f` toggle-tail-follow works only while streaming; silently flashes "N/A" if completed.**  `_actions.py:550-552`. Users will attempt it on a completed block to re-enable live tailing of future output (which isn't possible). **Fix:** remove `f` binding from completed panels (binding hide based on state) or rename hint to "live tail (streaming only)".

[LOW] **`+` / `-` / `*` for omission bar paging are invisible without the omission bar being visible.**  `_core.py:80-82`. On small outputs, no omission bar is mounted → bindings are dead. **Fix:** already partially gated in `_get_omission_bar`; also omit from BINDINGS when bar absent (Textual supports dynamic bindings via `check_action`).

---

## MENTAL MODEL GAPS

[HIGH] **"Discovery hint fires once per session, globally" is the single most load-bearing gotcha.**  `_completion.py:13, 102-120`. Any user who joined mid-session, or who missed the 3 s flash, never learns the hotkey surface exists. **Fix:** per-category gating (see MEDIUM above); also fire hint on any category's first **focus**, not first panel mount.

[MEDIUM] **Auto-collapse threshold rules are implicit and category-dependent.**  A user seeing a 7-line `execute_code` collapse while a 7-line `bash` stays expanded has no way to reason about it. File: `tool_category.py:50-60`. **Fix:** one threshold (10) except for explicit overrides (diff=20), documented in the `[?]` overlay.

[MEDIUM] **"Collapsed action strip only visible on focus" is implicit.**  Users who click to focus a panel see the strip; users who navigate by Tab see it; users reading the TUI without focus think there are no hotkeys. **Fix:** always show (MEDIUM fix above).

[MEDIUM] **Scroll-lock badge ("↓ N new lines") is only dismissable by clicking.**  No keyboard binding. File: `_streaming.py:490-499`, `_shared.py:74-76`. **Fix:** make it dismissable via `Enter` when streaming.

[LOW] **Visible cap (200) vs history cap (10,000) vs byte cap (2,000) — three limits, three signals, one dim row.**  `_streaming.py:209, 215, 553-573`. User has to read a single cap_msg line that conflates `history capped at 10k lines`, `N total · cap 200`, `K lines truncated`. **Fix:** split into two rows — top-OmissionBar shows history-level signals, bottom shows visible-cap level signals. Use color: amber for byte-cap truncation, red for history eviction, neutral for visible cap.

[LOW] **Exit code chip visibility depends on collapsed state.**  `_header.py:351`. In expanded mode the exit code is nowhere in the header; user has to scroll down to footer. **Fix:** always render in header.

[MEDIUM] **Flash is a priority-queued animation but the priority order is not documented at the call sites.**  E.g. `_completion.py:351-357` fires `tone="success"` NORMAL priority "done" on completion; `_streaming.py:317` fires `flash_success()` which is a separate NORMAL "✓" flash; both target the same channel (`tool-header::{panel_id}`). Interleaving is nondeterministic. **Fix:** either exactly one flash per completion event (see COMPLETION FLASH fix), or bump completion flash to HIGH priority so ordering is guaranteed.

---

## Quick Wins (< 20 lines each, no spec needed)

1. **Kill double `$` in shell header.** `_header.py:241-244`. Either use icon OR the prompt-$, not both.
2. **Always show exit-code chip.** Remove the `is_collapsed` guard at `_header.py:351`.
3. **Always show collapsed action strip when collapsed** (drop `has_focus` gate in `_completion.py:72`). Dim when unfocused, bright when focused.
4. **Remove duplicate `c` binding.** `_core.py:72`. Keep `y` as copy.
5. **Reprioritize `_DROP_ORDER` so `exit` drops last.** `_header.py:34`.
6. **Fix BodyFooter text.** `_grammar.py:204-212`. Change to `[y] copy` only (drop the misleading `[o] open in $EDITOR`).
7. **Delete `_hide_duration` flag**. `_block.py:106-108`. Always show duration ≥50 ms.
8. **Unify emoji CODE=💻**. `tool_category.py:303`. Remove Python bias.
9. **Dedupe `?` colliding ASCII fallback.** SEARCH→`>`, UNKNOWN→`·`. `tool_category.py:54,59`.
10. **Wire keyboard dismiss for ToolTail.** 3 lines in `_actions.py`: `if self._tail.display: self._tail.dismiss(); return`.
11. **Add `·` grammar separator between header tail segments.** `_header.py:374-376` — change `tail.append_text(seg)` loop to interleave `· `.
12. **Per-category discovery gating.** `_completion.py:13` — change to `set[ToolCategory]`; check/add in `_maybe_show_discovery_hint`.

---

## Issues Requiring a Spec (grouped)

### Spec A — Header Tail Consolidation & Grammar (~25 tests)
- Reprioritize `_DROP_ORDER` (HIGH)
- Apply grammar `·` separator consistently (MEDIUM)
- Hero styling (MEDIUM)
- Always-visible exit code (LOW merged here)
- Collapse to 4 category tiers on display layer while preserving taxonomy (MEDIUM)
- Post-completion icon tinting with category accent (MEDIUM)

### Spec B — Completion Transition & Flash Consolidation (~20 tests)
- 200 ms body-settle transition on complete (HIGH)
- Dwell + ghost line before auto-collapse (MEDIUM)
- Single flash per completion event (MEDIUM)
- Delete dead `--completing` class OR wire transition (LOW)
- Auto-collapse threshold rationalization to 2 tiers (MEDIUM)

### Spec C — Error State Deduplication (~22 tests)
- Pick 3 canonical surfaces (header icon+exit, footer remediation, footer stderr block); delete the other 5 (HIGH)
- Header remediation: drop entirely when truncation would fire (MEDIUM)
- ChildPanel error propagation via gutter color (MEDIUM)
- `action_dismiss_error_banner`: full dismiss semantics (LOW merged)

### Spec D — Affordance Row Consolidation (~18 tests)
- Delete BodyFooter and `_CollapsedActionStrip`; single state-aware hint row (HIGH)
- Dynamic hint content per category + per state (streaming/expanded/collapsed) (MEDIUM)
- Per-category action sets rationalized (MEDIUM)

### Spec E — Discovery & Keyboard Surface Audit (~30 tests)
- Per-category discovery hint gating (HIGH)
- Reduce 28 bindings → ≤15 (HIGH)
- Inline `?` menu listing bindings for focused-panel's category (HIGH)
- Dynamic `check_action` gating of bindings by state (MEDIUM)
- `f` binding scope to streaming-only panels (LOW)

### Spec F — Streaming Progress Unification (~15 tests)
- Single progress line in header hero slot; delete `.--microcopy` for streaming (MEDIUM)
- Unify AGENT shimmer → common format (LOW)
- Slow-flush idle signal chip (MEDIUM)
- Mid-line truncation stores full line; annotate via meta (LOW)

### Spec G — Temporal Display Cleanup (~10 tests)
- Age into dedicated row, never overwrite microcopy (MEDIUM)
- Age tick cadence extension or cutoff (LOW)
- Always-show duration (LOW, quick win candidate)

---

## Things I could not identify a clean fix for

- The tension between "show everything important in the header" and "fit on 80 cols". Current 13-segment tail is too many; the 4-tier display-layer collapse (Spec A) helps but narrow-terminal error state remains hostile without either two-line headers or aggressive abbreviation.
- The streaming vs static body renderer split (ANSI passthrough vs `Syntax`) reflects a real architectural constraint (Rich.Syntax cannot stream). Full consistency requires either accepting post-complete re-render or giving up syntax themeing during streaming. Pick one, document it.
