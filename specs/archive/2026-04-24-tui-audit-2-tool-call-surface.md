# Hermes TUI — Audit 2: Tool Call Surface

**Date:** 2026-04-24
**Branch:** feat/textual-migration
**Scope:** ToolHeader, ToolBlock/StreamingToolBlock, ToolPanel, ChildPanel, SubAgentPanel, OmissionBar, FooterPane, body_renderers/, tool_result_parse
**Question:** *When I look at a completed tool call, do I immediately understand what it did, whether it succeeded, and what matters about the result?*

---

## Verdict

The tool surface is the most-iterated area of the TUI (10+ "pass" specs in MEMORY) and shows it: the collapsed-header v4 hero/chip system genuinely answers "did it succeed and what did it do" at a glance for the common file/diff/shell cases. But the iteration debt has accumulated — `_DROP_ORDER`, `_DropOrder` (a custom list subclass for legacy test compat), 20+ key bindings on every ToolPanel, two parallel renderer registries (ABC `BodyRenderer` + legacy `StreamingBodyRenderer`), and three completion-path branches (ToolBlock, StreamingToolBlock, ChildPanel). Top strength: collapsed header carries real signal — icon + path + diff stats + exit chip + remediation. Top weakness: the FooterPane's affordance row (`[r] retry [e] copy err [o] open …`) is invisible until the panel is expanded, so the user can't act on a result without first paying the expand cost.

---

## Issues

### P0 — Critical

**[B1] Action affordances are invisible in collapsed state**
- What: FooterPane is `display: none` until `collapsed=False` (tool_panel.py:162). All single-key actions (`r` retry, `e` copy err, `o` open, `y` copy) are bound to ToolPanel, but the user has no on-screen indication they exist when the panel is collapsed (the default state for any non-trivial result). The collapsed header shows `hint:{remediation}` for shell errors only — no action keys.
- Why it matters: Tool blocks default to collapsed after completion. The most useful actions (retry on error, open output file) require expand-first-then-discover. For an error block where the user knows immediately they want to retry, this is two extra interactions before the keystroke.
- Suggested fix: When collapsed AND focused, render a 1-line action strip below the header (or extend the header tail) showing `[r]retry [e]err [o]open` for the actions that apply. Suppress when unfocused to keep idle quiet.

**[B2] Three parallel completion paths create transition jank**
- What: Streaming case: `StreamingToolBlock` (`_block.py:80`-derived) lives inside a `BodyPane`. On completion, `_complete()` (`_streaming.py:280`) flips `_header._is_complete=True`, stops pulse, calls `flash_success`, optionally mounts media — but the widget identity is preserved. Static case: `ToolBlock` is constructed fresh from finalized `lines/plain_lines`. ChildPanel: a third compose tree without a ToolAccent. The "transition" is actually three different code paths depending on which surface received the data.
- Why it matters: Behaviour drift between paths. `ToolBlock` has no ResultSummaryV4 path, no FooterPane, no action chips — so a tool result that arrives non-streamed (e.g. cached, replayed, or via a static API) gets a degraded UI vs the streamed case. Users likely never notice if 99% of calls stream, but the 1% that don't lose retry/copy/artifacts.
- Suggested fix: Always use `StreamingToolBlock` + `ToolPanel` for completion display, even for non-streamed results. `ToolBlock` should be deleted or reduced to a degraded fallback. The current bifurcation is invisible to the user but makes the codebase carry double the surface area.

**[B3] Auto-collapse loses scroll position for long results despite save/restore**
- What: `watch_collapsed` (tool_panel.py:610) saves `_visible_start` on collapse, restores on expand by calling `rerender_window(saved, end)`. But the restore only fires if `saved > 0` — first-time collapse has nothing to save. After auto-collapse on completion, expanding shows the *top* of the result (which for shell tools is often setup noise), not where the user was reading.
- Why it matters: User watches a long shell command stream, sees output of interest near the end, looks away, comes back to a collapsed block, expands → snapped to top. Has to scroll to bottom again.
- Suggested fix: When auto-collapse fires at completion, set `_saved_visible_start = max(0, total - visible_cap)` so re-expand restores the *tail* (where streaming ended). Make this explicit in `_apply_complete_auto_collapse`.

### P1 — Important

**[B4] `_DROP_ORDER` and `_DropOrder` legacy list subclass**
- What: `_DropOrder` is a `list` subclass that returns different items based on whether the caller stack contains `test_tui_polish.py` (`_header.py:34-52`). Real production order is `["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "remediation", "exit", "chevron", "flash"]` but tests see a legacy order via stack-frame inspection.
- Why it matters: Tests are lying to themselves; the production drop order is not what tests verify. Drop order matters for narrow terminals — the worst place for a silent test/prod divergence.
- Suggested fix: Update `test_tui_polish.py` to assert against the real `_DROP_ORDER`. Delete `_DropOrder` subclass and `_legacy` field. The shim was added during a refactor and never cleaned up.

**[B5] FooterPane action row is text, not interactive**
- What: Actions render as plain Rich `Text` (`tool_panel.py:300-305`) — `[r] retry  [o] open  [e] copy err`. They look like buttons, but only the keyboard bindings work. Mouse click does nothing.
- Why it matters: The visual style (bracketed key, label) is universally read as "button". Users will click. Discoverability of the keybindings is also low — even with the row visible, nothing teaches you that `r` triggers retry.
- Suggested fix: Either make them real `Button` widgets in a Horizontal (consistent with OmissionBar/FooterPane artifact buttons), or visually differentiate (no brackets — use `r retry · o open` style) so they read as keyboard-only hints. Consistency with artifact chips (which ARE buttons) is the bigger win.

**[B6] OmissionBar [more ▸] discoverability**
- What: OmissionBar bottom default shows `[show all] [hide]`. Advanced `[↑] [↓+N] [reset]` hidden behind `[more ▸]`. Reasonable progressive disclosure, but `[hide]` is opaque — does it hide the bar? Hide the result? Actually it caps back to default 200-line view. Label was renamed `[reset]` for the advanced case but the visible default kept `[hide]`.
- Why it matters: Ambiguous default action label. User who pressed `[show all]` then wants to undo will look for "collapse" or "reset", not "hide".
- Suggested fix: Rename `[hide]` → `[reset]` for the visible default. Match the advanced label so the same word means the same thing. The advanced `[reset]` button can then be removed (it's literally a duplicate).

**[B7] SubAgentHeader badges don't communicate "running"**
- What: `SubAgentHeader.update` shows `{N} calls · {N} errors · {duration}` (sub_agent_panel.py:51-65). No glyph indicates the sub-agent is still running vs completed. Done state adds `--done` class (visual style depends on TCSS). Running state has no badge.
- Why it matters: User browsing a completed conversation can't distinguish "sub-agent ran 5 tools and finished" from "sub-agent ran 5 tools so far and is still going" without watching for live updates.
- Suggested fix: Add running glyph (e.g. `●` pulsing) to badge segments when `subtree_done is False`. Drop it on completion. Mirrors the top-level `● running` state in StatusBar.

**[B8] FooterPane `compact` class hides stderr but no UI exposes the toggle**
- What: TCSS rule `FooterPane.compact > .footer-stderr { display: none; }` (tool_panel.py:175). No code path adds `compact` class; the alt+c binding on ChildPanel toggles `--compact` on the panel, not on the footer. So the stderr-hiding compact class is dead in production.
- Why it matters: Either an incomplete feature or dead CSS. Either way confusing for someone reading the code expecting it to work.
- Suggested fix: If intended: wire ChildPanel's compact mode to also toggle `compact` on its `_footer_pane`. If not: delete the rule. Likely the latter — alt+c documentation says it's for panel-level compact, not footer-level.

**[B9] 30+ key bindings on every ToolPanel with no on-screen reference**
- What: Per-panel bindings include `y`, `Y`, `c`, `C`, `H`, `I`, `u`, `o`, `e`, `p`, `+`, `-`, `*`, `r`, `E`, `O`, `f`, `j`, `k`, `J`, `K`, `<`, `>`, `f1`, `P`, `x`, `?`. The `f1` binding shows help — that's the only discovery path. There's no overlay on focus, no tooltip, no command palette filter.
- Why it matters: Power-user-friendly (lots of keys), discovery-hostile (no surface). Bindings overlap with global app shortcuts (e.g. `c` for copy in browse mode).
- Suggested fix: Make `f1` the discovery anchor — add a focus-hint pill `[F1] keys` in `_hint_row` when ToolPanel gains focus for the first time. Consider also adding a "frequent" subset to the FooterPane action row: `c y o r ?` are the common 5; the rest can stay help-only.

**[B10] `EmptyStateRenderer` masks empty-vs-failed distinction**
- What: `pick_renderer` rule 4: `EMPTY → EmptyStateRenderer` (body_renderers/__init__.py:74). For a shell command that produced no output but exited 0 (success-empty) and a search that found 0 matches (intentional empty result), both get the same EmptyStateRenderer. Header tail does encode `exit: ok` vs missing exit code, but body looks identical.
- Why it matters: User can't tell at a glance "tool ran fine, no output to show" from "tool ran fine, no matches" without reading the header carefully.
- Suggested fix: Pass kind context to EmptyStateRenderer and let it customize message: shell→"(no output)", search→"No matches", file→"Empty file", etc. Cheap polish for high readability gain.

**[B11] StreamingToolBlock completion `flash_success` always fires, including on error**
- What: `_complete` calls `self._header.flash_success()` on line 313 unconditionally, after the `set_error(is_error)` call. There IS a `flash_error` method but the success flash is the only one called.
- Why it matters: Visual misinformation. Error blocks briefly flash `✓` on completion before settling to error styling. Subtle but contradictory signal.
- Suggested fix: Branch — `flash_error()` if `is_error else flash_success()`.

### P2 — Polish

**[B12] Diff renderer "pending_removed" word-diff has no anchor for non-pair cases**
- What: `_block.py:166-209` pairs consecutive `-`/`+` lines for word-level diff highlighting. Adjacent unpaired removals (e.g. 3 deletions then 1 addition) only word-diff the last removed/added pair; preceding deletions render as plain `-` lines. Not wrong — just inconsistent visual within one diff hunk.
- Why it matters: Eye expects all `-`/`+` pairs to share visual treatment.
- Suggested fix: Either extend the word-diff to N-to-N pairing (use difflib `SequenceMatcher` on full chunks) or document the 1:1 limitation in code. The current behaviour is an artifact of the streaming-friendly single-line pairing.

**[B13] FooterPane.compose stores widget refs as instance attrs without type checks**
- What: `_content`, `_stderr_row`, `_remediation_row`, `_artifact_row`, `_diff_affordance` are assigned in `compose()` (tool_panel.py:209-218). If compose runs twice (mount/remount), refs point to the new widgets but old ones may still receive updates if cached elsewhere.
- Why it matters: Latent bug if the widget is detached/reattached. Not currently a user-visible issue.
- Suggested fix: Convert to `query_one`-on-demand in the update methods, or document that FooterPane is not re-mountable.

**[B14] ChildPanel `set_compact(False)` on error: irreversible auto-uncompact**
- What: When a child panel completes with error, `set_result_summary` (child_panel.py:86-87) auto-uncompacts. No way to recompact afterward except `alt+c`, but the user may want to glance at the error then collapse the noise — currently they have to alt+c twice (once because compact-mode and collapsed are independent).
- Why it matters: Mild — overrides user preference (compact-by-default for sub-agent children).
- Suggested fix: Auto-uncompact ONLY if the user has not previously interacted with the panel (track a `_user_touched` flag). Once user has set compact mode, respect it.

**[B15] `_safe_collapsed` (header.py:58) walks panel→header fallback chain with try/excepts**
- What: Three-level fallback (`panel.collapsed` → `header.collapsed` → `header.__dict__.get("collapsed")`) silently catches all exceptions. Suggests historical races where `_panel` was None or `collapsed` reactive wasn't set up yet.
- Why it matters: Defensive code that hides actual bugs. The reactive is initialized in class body so should always exist; missing _panel is a wiring bug.
- Suggested fix: Replace with `header._panel.collapsed if header._panel else False`. If raises, surface the bug rather than silently degrade.

**[B16] tool_panel.py 1745 lines, 30+ action methods**
- What: `tool_panel.py` is the largest module after `tool_blocks/`. Many actions (`action_scroll_body_*` x6, `action_copy_*` x6, `action_open_*` x2) could group into helpers/mixins.
- Why it matters: Code health, not user-facing. But this is also where most TUI changes land — the file is a hot edit zone.
- Suggested fix: Extract to mixins (`_ToolPanelScrollMixin`, `_ToolPanelCopyMixin`) or move helpers to `tool_panel_actions.py`. Match the input/widget.py mixin pattern.

---

## Themes

- **DISCOVERY-DEBT** (B1, B5, B6, B9): Many actions exist; few are discoverable without reading docs/code.
- **COMPLETION-PATH-DRIFT** (B2, B11, B14): Multiple completion code paths produce subtly different UX.
- **STATE-RESTORATION** (B3, B7): Collapsing/expanding/sub-agent running don't communicate position or liveness.
- **LEGACY-SHIMS** (B4, B8, B15): Test-only subclasses, dead CSS, defensive try/excepts from past refactors.
- **EMPTY-VS-FAILED-LEGIBILITY** (B10): Empty results across categories collapse to one renderer.
- **CODE-HEALTH** (B13, B16): Large modules, instance-attr widget refs, accumulated complexity from 10+ iteration passes.

---

## Quick Wins (< 1 day each)

- Fix `flash_success` on error path (B11) — branch one line.
- Rename OmissionBar `[hide]` → `[reset]` (B6) — one string + delete the duplicate advanced reset.
- Customize `EmptyStateRenderer` message per category (B10) — pass `payload.category` to renderer.
- Restore tail on auto-collapse (B3) — set `_saved_visible_start = total - cap` in `_apply_complete_auto_collapse`.
- Delete `_DropOrder` subclass and update `test_tui_polish.py` to real order (B4).
- Add `●` running glyph to SubAgentHeader badges when `not subtree_done` (B7).
- Either wire or delete the unused `FooterPane.compact` rule (B8).

## Bigger Bets (architectural)

- **Visible action affordances when collapsed+focused** (B1). Add a 1-row action strip on focus for the 3-5 most useful actions per category. This is the single highest-leverage UX change in this audit — it eliminates "expand to discover, then act" for the common case.
- **Unify completion paths** (B2). Always use `StreamingToolBlock` + `ToolPanel`; delete `ToolBlock` or demote to a degraded fallback. Current bifurcation costs maintenance and creates UI drift between streamed and non-streamed results.
- **Real buttons vs hint text** (B5). Decide once: action row is keyboard-only (then style as hints, no brackets) or fully interactive (then real Button widgets, mouse-clickable, consistent with artifact chips). Today's hybrid signals "click me" but only keyboard works.
- **Action discovery layer** (B9). 30+ keys per ToolPanel needs a discovery story. Options: (a) auto-show focus-hint pill `[?] keys` on first focus per session; (b) inline subset in FooterPane action row; (c) extend `f1` help to be context-sensitive to the focused panel's category.
