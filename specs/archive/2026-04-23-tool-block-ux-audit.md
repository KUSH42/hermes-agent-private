# Tool Block UX Audit — 2026-04-23

The tool-block stack is mature: width-aware tail trimming with a stable `_DROP_ORDER`, a binary `collapsed` reactive, a tiered hint model, R10's explicit exit chip, and a two-tick completion sequence that lets users see the final state before auto-collapse fires. The biggest risk is **discoverability**: the only visible expand/collapse cue is the chevron, which can be trimmed away on narrow terminals or for small bodies, and the one-shot "(Enter) toggle" hint fires only once per panel and only on first focus — new users on a wide screen with mouse-only habits can sit in front of a collapsed block with no idea it's openable. A secondary risk is the `OmissionBar` "[hide]" label, which is ambiguous between "hide this bar" and "collapse the visible window" and disables itself in the default state with no explanation.

There are **no P0 issues**. All findings are P1 / P2 polish.

## Issues

### [B-1] Chevron is the only inline expand affordance and can be trimmed off — P1
**What:** The collapse/expand chevron (`▸` / `▾`) is appended as a normal tail segment and competes for tail budget with everything else. On a narrow terminal it is dropped near the end of `_DROP_ORDER` (so it survives most pressure), but for short-line tools (`_has_affordances=False`, ≤ COLLAPSE_THRESHOLD = 3 lines) the chevron is never emitted at all (`_header.py:288–290`). A user looking at a header has no way to know whether clicking it does anything.
**Why it matters:** Learnability. The on-focus "(Enter) toggle" flash (`tool_panel.py:1443–1453`) only fires once per panel lifetime (`_toggle_hint_shown` guard), only when there are affordances, and only after focus — mouse-only users on small outputs never see it.
**Evidence:** `_header.py:288–290`, `tool_panel.py:1443–1453`, `_block.py:226` (`if not self._has_affordances: return`).
**Recommended fix:** When `_has_affordances=False`, render a faint "·" instead of nothing so headers always show *something* in the chevron slot — signals "header is non-interactive". Separately: persist `_toggle_hint_shown` per-session, not per-panel (or re-flash on hover for ≥ 1.5 s).

### [B-2] Two-tick completion hides the moment of state change — P2
**What:** `set_result_summary` runs Tick 0 (header text update, footer render, post Completed) and `call_after_refresh(_post_complete_tidy)` runs Tick 1 (auto-collapse + flash). There is no transient `--completing` style — the panel jumps from "spinner + streaming" straight to "final header" with the auto-collapse flash one frame later. Users tracking a fast tool may miss the result entirely if it auto-collapses sub-frame.
**Why it matters:** Power-user efficiency. Skim-readers lose the "✓ +12 -3" hero before they can read it because the collapse flash dominates the line a frame later.
**Evidence:** `tool_panel.py:859–966` (Tick 0 / Tick 1 flow); `tool_panel.py:706–708` (auto-collapse flash). `flash_success()` at `_streaming.py:322` already fires from `complete()` *before* Tick 0/1 runs, so by the user's POV three things happen on one tick boundary: spinner stop, ✓ flash, hero appear, collapse.
**Recommended fix:** Add a `--completing` class that lives 200–400 ms between Tick 0 and Tick 1, with a subtle accent border-left brighten. Separately: only fire the auto-collapse flash *after* the hero text has been on-screen for ≥ 250 ms (use `set_timer`).

### [C-1] Stderr warning chip ("⚠ stderr (e)") is redundant when expanded and easy to miss when collapsed — P1
**What:** The `stderrwarn` segment only renders when **both** the panel is collapsed AND `_tool_icon_error` is true AND `_result_summary_v4.stderr_tail` is non-empty (`_header.py:300–311`). On expand, the chip disappears. But the FooterPane stderr row only displays when expanded. So in the collapsed state the user sees "⚠ stderr (e)" but no preview; on expand they see the preview but lose the "press e" hint.
**Why it matters:** Error recoverability. The hint key `(e)` is only documented inside the chip itself, and only when collapsed. User opens to read the error → forgets the keybind → no longer sees it.
**Evidence:** `_header.py:300–311`, `tool_panel.py:296–301`.
**Recommended fix:** Mirror the `(e)` key affordance into the FooterPane action row's "copy err" label as `[e] copy err` (this row already exists at `tool_panel.py:282–289`, so it already shows; the issue is the chip is the only place "stderr exists" is signalled when collapsed).

### [C-2] Error remediation row lives in FooterPane only — invisible when collapsed — P1
**What:** `_post_complete_tidy` always expands on error (`tool_panel.py:976–978`), which mitigates this for the first reading. But once the user collapses (Enter) to keep scanning, the "(timeout) increase timeout_sec" remediation hint vanishes — only `error_kind` glyph survives in the icon.
**Why it matters:** Error recoverability. Remediation text is the most actionable string the panel produces; losing it on collapse is the wrong direction.
**Evidence:** `tool_panel.py:917–944` (remediation_row in FooterPane); `tool_panel.py:613–616` (collapse hides body & footer).
**Recommended fix:** When `is_error` and remediation is set, append a one-line `Chip("hint: …", remediation)` style segment to the header tail that only appears in `collapsed && is_error`. Position before `exit` in `_DROP_ORDER` so width pressure drops the hint first, then exit.

### [C-3] error_kind glyph swap reaches into icon mid-render and loses the category icon — P2
**What:** When `_tool_icon_error and self._error_kind`, the tool icon is replaced by the `_error_kind_display` icon (`_header.py:193–201`) and again in the hero (`_header.py:247–257`). The category signal (file vs shell vs web vs mcp) disappears entirely on errors. Two errors of different categories look identical.
**Why it matters:** Visual hierarchy coherence. Category color + icon is a primary signal; replacing both with a generic error glyph collapses category information.
**Evidence:** `_header.py:192–217`.
**Recommended fix:** Keep the category icon, render the error_kind glyph as a *prefix* on the hero text (already done at line 255). Don't substitute `icon_str` itself.

### [D-1] ChildPanel suppresses the gutter prefix but inherits ToolPanel keybinds, including `space` shadowing — P2
**What:** `ChildPanel` adds `Binding("space", "toggle_compact", priority=True)` and `Binding("enter", "toggle_collapse", priority=True)` (`child_panel.py:15–19`). Top-level ToolPanel removed `space` (comment at `tool_panel.py:455`). Children get a different muscle memory than parents.
**Why it matters:** Power-user efficiency. A user who learned "Enter toggles, Space pages" on top-level panels enters a sub-agent and Space now collapses to compact. Surprising.
**Evidence:** `tool_panel.py:455`, `child_panel.py:15–19`.
**Recommended fix:** Either restore `space` on top-level (consistent), or rebind ChildPanel's compact-toggle to a chord/Ctrl key. Document the divergence in the F1 help if kept.

### [D-2] SubAgentPanel binary collapse hides child status entirely — P2
**What:** When `SubAgentPanel.collapsed=True`, `body.display=False` (`sub_agent_panel.py:158`). The header keeps `child_count` / `error_count` / duration badges (`sub_agent_panel.py:40–77`) which is good. But individual child errors are aggregated into a single `error_count` — you can't tell *which* child failed without expanding.
**Why it matters:** Error recoverability for nested agents. A 12-call sub-agent with 1 timeout is indistinguishable from a 12-call sub-agent with 1 auth error in the collapsed view.
**Evidence:** `sub_agent_panel.py:139–158`, `sub_agent_panel.py:40–77`.
**Recommended fix:** When `error_count > 0`, append a comma-separated mini-list of error_kind glyphs (max 3) to the badges row, e.g. `12 calls  ⏱ 🔒  · 4.2s`. Drops first under width pressure.

### [E-1] OmissionBar "[hide]" is ambiguous and disabled-by-default with no explanation — P1
**What:** Default bottom bar shows `[show all]  [hide]`. `[hide]` is wired to "reset to default visible window" (`_shared.py:686–687`) but its label suggests "hide this bar". It is also disabled when `at_default == True` (`_shared.py:649–650`), i.e. exactly when a new user first sees it. So users encounter `[show all] [hide(disabled)] [more ▸]` and the only enabled action grows the panel — they can't tell that `[hide]` is the inverse of `[show all]`.
**Why it matters:** Learnability + recoverability. After hitting `[show all]` on a 5000-line output, the user instinctively reaches for the now-enabled `[hide]` to undo — fine — but the label still suggests "hide bar" and they may avoid it for fear of losing the controls.
**Evidence:** `_shared.py:546–554`, `_shared.py:649–650`, `_shared.py:686–687`.
**Recommended fix:** Rename `[hide]` to `[reset]` or `[default view]`. Don't disable it at default — instead show it dim with a tooltip "already at default view" so the affordance stays discoverable. `_reset_label()` exists already (`_shared.py:498–510`) — reuse it for the primary button.

### [E-2] OmissionBar bottom-bar visibility flips abruptly on truncation — P2
**What:** `show_bottom = (visible_end < total) or bool(cap_msg)` (`_streaming.py:593`). For a streaming tool that crosses VISIBLE_CAP mid-stream, the bar appears suddenly mid-output. No animation, no precedent. For a tool that produces exactly 200 lines, the bar appears on line 201.
**Why it matters:** Visual hierarchy coherence — sudden new-row insertion at the bottom of a tool block during streaming makes the block jump.
**Evidence:** `_streaming.py:578–603`.
**Recommended fix:** Pre-mount the bottom bar with `display: none` once `total > visible_cap * 0.8` (warn-zone), then make visible via class toggle. Or use a 1-line CSS transition on opacity if Textual supports it on Static height-1 widgets (likely not — fall back to pre-mount).

### [F-1] Tail trim drops `flash` first — user feedback is the most expendable info — P2
**What:** `_DROP_ORDER = ["flash", "linecount", "chip", "hero", "diff", "stderrwarn", "exit", "chevron"]`. Flash is the *response* to a user action ("copied stderr", "edit cmd", "(Enter) toggle"). On a narrow terminal it disappears before linecount/chip/hero. So the very feedback that confirms the user's keypress vanishes silently.
**Why it matters:** Power-user efficiency. The user pressed `c` and got nothing on screen — did it work? They can't tell.
**Evidence:** `_header.py:32`.
**Recommended fix:** Move `flash` to the end of `_DROP_ORDER` (drops *last*, never trimmed for short messages). Constrain `_flash_msg` to ≤ 16 cells when narrow.

### [F-2] Two duration segments can be appended in non-streaming branch — P2
**What:** In `_render_v4`, the streaming branch appends a duration after spinner (`_header.py:243–244`). The completed branch appends another duration at line 292–293. Both branches are mutually exclusive (`if self._spinner_char is not None: ... else: ...`), so this is correct in practice — but `_DROP_ORDER` has only one `"duration"` slot, and `_trim_tail_segments` will drop both copies when iterating reversed. Not a bug today, but a footgun for the next person editing this method.
**Why it matters:** Maintainability. The duplicate `tail_segments.append(("duration", ...))` calls are confusing.
**Evidence:** `_header.py:243–244` and `_header.py:292–293`. Note `_DROP_ORDER` doesn't include "duration" at all (line 32) — duration never gets trimmed.
**Recommended fix:** Add `"duration"` to `_DROP_ORDER` between `linecount` and `chip` (it's redundant info when hero is present), or refactor so duration is appended exactly once after the if/else.

### [F-3] Gutter color and accent color use overlapping CSS variables — P2
**What:** `_focused_gutter_color = css.get("rule-accent-color", _GUTTER_FALLBACK)`, fallback `_GUTTER_FALLBACK = "#FFD700"` (gold). But `tool_panel.py` `_TONE_STYLES["accent"] = "bold cyan"`. So a panel can simultaneously show a gold gutter (focus state) and a cyan accent flash. Two "accent" colors disagreeing.
**Why it matters:** Visual hierarchy coherence — accent should be one color across a session.
**Evidence:** `_shared.py:119`, `_header.py:120`, `tool_panel.py:30`.
**Recommended fix:** Make `_GUTTER_FALLBACK` derive from `$accent` token (resolved at first paint). Audit all `bold cyan` literals in tool_panel.py.

## What's working well

- R10 explicit exit code in collapsed header is **clean and correct** — `exit 1` (red) for non-zero, `ok` (dim green) when no hero, suppressed when hero already says "✓" (`_header.py:313–322`, tests `test_t01`–`test_t04`).
- `_DROP_ORDER` having `chevron` at the very end means the toggle affordance survives narrow terminal pressure better than any other tail segment — correct prioritization.
- Two-tick completion sequence (Tick 0 lands the result, Tick 1 auto-collapses) is the right shape; the user does see the final state briefly before collapse.
- Error path always force-expands at `_post_complete_tidy:976–978` — correct, errors should never be hidden by default.
- `_has_affordances` gate (`_header.py:83`, `_streaming.py:150`) correctly suppresses the chevron when there's nothing to expand to.
- The hint-tier model in `_build_hint_text` (`tool_panel.py:1479–1556`) — Primary (always) + Contextual (wide only) + Power-behind-F1 — is a textbook progressive-disclosure design.
- Gutter glyph hierarchy `┊` (idle) → `┃` (focused) → `└─/├─` (child diff/last) → 4-cell padded for nested ChildPanel is consistent and reads well as a tree.
- OmissionBar's `[more ▸] / [less ◂]` toggle for advanced controls is a clean two-tier disclosure (`_shared.py:559–569`).
- FooterPane's narrow-mode class toggle (`tool_panel.py:405–409`) hides stderr_tail block on narrow widths to preserve the action row — correct priority.
- The path-clickable-takes-precedence-over-collapse rule in `on_click` (`_header.py:462–471`) means file paths are always one-click openable — high-value affordance preserved.

## Open questions for the team

1. Should `space` be uniformly bound across ToolPanel and ChildPanel? Today they diverge (top-level: page-down; child: toggle-compact). Pick one model.
2. Auto-collapse threshold per-category lives in `_CATEGORY_DEFAULTS[...].default_collapsed_lines` with a special-case override for diff (=20). Should diff threshold be user-configurable? Diff readers vary widely.
3. R10 added `ok` chip when no hero (`_header.py:319–320`). Is `ok` ever useful, or is the absence of an error chip already sufficient? Removing it would free tail budget.
4. Should the "stderr exists" signal stay attached to the icon (always visible via color/icon swap) instead of as a separately-droppable `stderrwarn` segment? Today both exist; either could go.
5. Sub-agent error aggregation: is the team OK with losing per-child error_kind detail in the collapsed parent header, or should the badges row carry mini-glyphs?
6. The two-tick completion sequence has no visible "completing" intermediate state. Worth adding a 200–400 ms `--completing` class for visual continuity, or is the current snap-to-final preferable for speed?
