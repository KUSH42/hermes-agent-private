# PlanPanel (R1) — UI/UX Audit

**Date:** 2026-04-23
**Scope:** `hermes_cli/tui/widgets/plan_panel.py`, `hermes_cli/tui/plan_types.py`, integration in `app.py` + `services/tools.py` + `hermes.tcss`
**Verdict tag:** Mixed — keep, but ship P0 changes before declaring "done"

---

## Executive summary

PlanPanel correctly identifies a real problem (in a 30+ tool turn the user loses sight of "what is happening *now* vs what comes next"), but the current design tries to mirror — rather than complement — the ToolPanel scroll area. The result is heavy duplication (Done section ≈ scrollback), redundant information density (1-second elapsed ticker for fast tools, full token+cost line during active execution), and a max-height that bites hard on small terminals. The widget earns its real estate when the queue is large and tools are slow; below ~8 calls or above ~50 it is either dead weight or an aggressive viewport tax. Strong P0 fixes: kill the Done section, hide Budget during active execution, drop the 1Hz tick to ≥2s with monotonic display, and stop the cognitive split by linking each Now/Next entry back to its scrollback ToolPanel via focus jump. The chip-collapsed form is the right default — it should be the default state, not the expanded form.

---

## Answers

### Orientation vs noise

**1. Now/Next/Done layout — orient or split?**
Split. The scroll area already shows a "now" signal (the active ToolPanel with its spinner + `--completing` class from the recoverability spec) and a "done" signal (every prior ToolPanel above it, in order, with exit codes after R10). PlanPanel re-renders the same data with a different shape three rows away, forcing the eye to reconcile two timelines. The only piece that is genuinely additive is **Next** — the agent's intended-but-not-yet-started queue, which the scroll area cannot show. Now is partly additive (single-line summary vs full ToolPanel header) but mostly redundant. Done is pure duplication.

**2. Useful turn sizes.**
- **3 tools:** liability. Strip occupies 4–6 rows for content the user just read 3 lines up. `--active` toggling causes layout reflow with every batch.
- **8–15 tools:** sweet spot. Next section earns its keep; Now is a useful at-a-glance.
- **30 tools:** still useful for Next, but Done becomes a noisy waste — the scroll area carries the same information with richer affordances.
- **50 tools:** liability again — `_MAX_VISIBLE = 5` with `+45 more` is information-poor; the chip header (`1▶ · 5▸ · 44✓`) is more informative than the expanded form, suggesting expansion is the wrong default at large queue sizes.

**3. Done section — useful or redundant?**
Redundant. Every entry duplicates a ToolPanel that is already visible (or one keystroke away via browse mode). The only unique piece of data is the per-call duration `(123ms)`, which the ToolPanel header could carry instead. **Recommend deleting `_DoneSection` outright** and surfacing the `done` count in the chip + header summary only.

### Information hierarchy

**4. Chip summary `1▶ · 3▸ · 7✓` — right?**
Almost. Missing:
- **Failed count.** ERROR is silently folded into `done` in `_rebuild_header` (line 525). On a turn with 2 failures the user has no signal until they scroll. Add `· 2✗` when `>0`.
- **Elapsed turn wallclock.** `[42s]` or `[2m14s]` — the single most useful number for "is this turn going to finish soon" and it is currently buried inside `_NowSection` per-call.
- **Budget.** Should be in the chip when collapsed (it's already in BudgetSection); don't make the user expand to see cost.

Proposed chip: `Plan ▸  1▶ 3▸ 7✓ 2✗ · 42s · $0.12`

**5. 1-second elapsed ticker — helps or distracts?**
Distracts. `_NowSection._tick` (line 141) re-renders the entire Now line every second by string-stripping `"  ["` and reattaching `[Ns]`. Three problems:
1. Most tools complete in <2s; the timer never even ticks for read/grep/edit and just adds churn for bash/agent.
2. The string-rstrip approach (`text.rfind("  [")`) is fragile and will break if any label contains `"  ["` (markdown, code labels, JSON).
3. 1Hz refresh on a docked widget triggers layout work every second for the entire turn duration. Combined with the per-tool spinner (M4) and ThinkingWidget v2 animation, this is wasted frame budget.

Recommend: tick at 2s, only after `elapsed >= 3` (so the field appears for slow tools only), and store `_base_text` separately rather than reverse-parsing it.

**6. BudgetSection placement.**
Wrong location during active turns. Cost climbing in real time during execution invites anxiety-watching ("is this $0.40 query still going?"). Token counts mid-turn are also misleading because `tokens_out` is incomplete until the turn ends. Recommend:
- During active turn: show only `$0.12` (cost so far) in the chip header; hide the full BudgetSection row.
- After turn ends: surface a single-line summary `$0.12 · 4.3k↑ 12.1k↓ · 8s` for ~5s, then collapse.
- Click→UsageOverlay stays.

### Visual design

**7. `max-height: 12` on a 30-row terminal.**
40% viewport tax during expansion is too much. With Now (1 row) + Next (1 header + 5 rows + 1 overflow) + Done (1 + 5 + 1) + Budget (1) + Header (1) = 16 rows of *intended* content already exceeds the 12-row cap, so the user gets clipped sections silently. Recommend:
- Cap at 8 rows after deleting Done.
- Use `max-height: 25%` of screen on terminals <40 rows; explicit `12` only on ≥40-row.
- The R2 panes spec's left pane gives a natural alternative location for "expanded plan" — make that the canonical home and keep the dock-bottom form as a 1-2 row chip always.

**8. `+N more` overflow.**
Right affordance for chip mode, weak for expanded mode. The `_expanded` reactive on `_NextSection` (line 191) exists but has no keybinding wired — there is no way to expand. Either:
- Wire `Shift+F9` (or click on the "+N more" line) to flip `_expanded`, or
- Drop `_expanded` entirely and let the count in the header serve as overflow signal.

The `id="next-more"` and `id="done-more"` Static widgets are mounted but never receive any click handler — pure visual debt.

**9. Color semantics.**
`$plan-now-fg = #00bcd4` (cyan) and `$plan-pending-fg = #777777 60%` are the right *direction* but wrong calibration. Cyan is also `$accent-interactive` — used for hover/focus throughout the app — so the Now line competes for the same color slot as every interactive affordance. Recommend a dedicated accent (warm yellow/amber `#ffb454`) for Now to read as "in flight" rather than "clickable". Pending muted grey at 60% is fine; consider `$text-muted` instead of a hardcoded `#777777` so skins (tokyo-night, catppuccin) inherit correctly. Done glyph `✓` should pick up `$success-fg`; ERROR glyph `✗` should be `$error-fg` — currently both inherit `$plan-pending-fg` (line 220 cascade) which mutes failure signals.

**10. Header chevron + F9 dual-pathway.**
Confusing on two counts:
1. F9 binding is undiscoverable — no hint anywhere in the UI; `_PlanPanelHeader` doesn't render a "F9" badge like other keyed widgets do.
2. `app.plan_panel_collapsed` defaults to `True` (`app.py:366`) but `PlanPanel._collapsed` initialises `False` (line 426), so the visible state on first render depends on watcher firing order. The `_on_collapse_changed` watcher (line 491) reconciles this but creates a flash on mount.
Fix: initialise `_collapsed = True` and add a `[F9]` micro-badge to the header right side.

### Interaction model

**11. Read-only — should there be keyboard nav?**
Yes. The biggest UX win available is: **arrow-up from the input lands focus on the Now line; Enter scrolls the corresponding ToolPanel into view and focuses it**. This collapses the Now/Next/Done duplication problem by making PlanPanel a *navigator* into the scroll area rather than a parallel display. Tab cycle: Now → Next entries → Done → Budget. Mouse: clicking any line scrolls/focuses the matching ToolPanel.

**12. ≥140 cols → Horizontal layout.**
140 is too high. Most modern wide-terminal users sit at 120–160 cols. Drop to 110 cols. Also: the horizontal arrangement `[Now | Next | Done | Budget]` with `width: 1fr` each gives Now (1 entry) the same horizontal real estate as Next (5 entries) — Now should get `width: 2fr`, Next `3fr`, Done `2fr` if kept, Budget `auto`.

**13. Pop-in/pop-out on `--active` toggle.**
Disrupts reading. Each new tool batch causes `_on_planned_calls_changed` (line 458) to flip `--active`, and at end-of-batch the panel disappears, jumping the scroll area up by 4–12 rows mid-read. Recommend: once shown in a turn, stay shown until next user input (or 3s after last DONE), then collapse to chip rather than fully hide. Use `display: none` only when `len(planned_calls) == 0 and turn_idle > 3s`.

### Competitive analysis

**14. What to borrow.**
- **lazygit's right-pane diff:** focus-driven content. Selecting a file shows its diff. PlanPanel should mirror this — selecting a Next entry should preview args/expected effect, not just rerender a static label.
- **htop's process list:** color-graded duration column (green <100ms, yellow <1s, red >5s). Replace the `(123ms)` text with a colored micro-bar.
- **tmux status line:** *minimal by default, expand on demand.* tmux never gives you 12 rows of status — it gives you 1, with everything important encoded in glyphs and counts. The chip form is closest to this; make it the canonical state.
- **VS Code bottom status bar:** segmented click-targets (branch, errors, warnings, encoding). Each is one glyph + count. Apply this to the PlanPanel chip: `[1▶] [3▸] [7✓] [2✗] [42s] [$0.12]` where each segment is independently clickable (▶ → focus active ToolPanel; ✗ → jump to first error; $ → UsageOverlay).
- **tig/lazygit dock convention:** the dock-bottom strip is *for actions and counts*, never for content. PlanPanel currently violates this by showing tool labels in Done.

### Verdict

**15. Net verdict — direct.**
PlanPanel orients on medium turns (8–15 tools) but adds noise on small turns and on large turns it becomes a smaller, lossier copy of the scroll area. The Done section is dead weight, the 1Hz timer is wasted budget, and the expansion default is inverted (chip should be default). Net: **net positive at chip size, net negative when expanded as currently scoped.** Ship the P0 changes — most of them are surgical — and it becomes one of the strongest widgets in the TUI.

**16. Recommendations ranked.**

#### P0 — ship before the next merge

| # | Change | Files |
|---|--------|-------|
| P0-1 | Delete `_DoneSection` and all its mounting (`compose`, `_rebuild_done`, TCSS rule). Surface done count in chip header only. | `plan_panel.py:241-302`, `_rebuild` line 515, `hermes.tcss:224` |
| P0-2 | Default `plan_panel_collapsed = True` AND init `PlanPanel._collapsed = True` to match — avoid mount flash. Make chip the canonical state. | `app.py:366`, `plan_panel.py:426` |
| P0-3 | Drop `_NowSection._tick` from 1Hz to 2Hz (`set_interval(2.0, ...)`), and only show `[Ns]` when `elapsed >= 3`. Store `_base_text` instead of reverse-parsing. | `plan_panel.py:127-157` |
| P0-4 | Add ERROR count to chip: `… 7✓ 2✗`. Split `done` in `_rebuild_header` (line 525) into success vs error. | `plan_panel.py:517-530` |
| P0-5 | Hide `_BudgetSection` while any RUNNING; show only post-turn for 5s, then collapse to chip. Cost-only segment in chip during run. | `plan_panel.py:309-349`, `_on_planned_calls_changed` line 458 |
| P0-6 | Stop `display: none` flicker — keep `--active` for ≥3s after last DONE before hiding. | `_on_planned_calls_changed` line 458 |

#### P1 — next iteration

| # | Change | Files |
|---|--------|-------|
| P1-1 | Wire keyboard focus: Now/Next entries become focusable; Enter scrolls matching ToolPanel into view + focuses it. Click does same. | new `_NowEntry(Static, can_focus=True)`, dispatcher in `app.py` for `tool_call_id → ToolPanel` |
| P1-2 | Per-segment click on chip header: `[1▶][7✓][2✗][$]` each routed independently. | `_PlanPanelHeader.compose` to use 4–5 Statics with click handlers |
| P1-3 | Add `[F9]` micro-badge to header right side; align with other keyed widgets. | `_PlanPanelHeader.update_header` line 372 |
| P1-4 | Replace hardcoded `#00bcd4` with a dedicated `$plan-now-fg` (warm amber) so it doesn't collide with `$accent-interactive`. Add to all 6 skin .tcss files. | `hermes.tcss:25`, all `skins/*.tcss` |
| P1-5 | Color-grade duration: green `<100ms`, default `<1s`, yellow `<5s`, red `≥5s`. (If Done kept; otherwise apply to Now elapsed.) | `_format_plan_line` or `_DoneSection.update_calls` |
| P1-6 | Drop horizontal-layout breakpoint from 140 → 110 cols; widths `2fr / 3fr / auto`. | wherever the breakpoint lives (likely `app.py` or `panes.py`) |

#### P2 — nice-to-have / consider later

| # | Change |
|---|--------|
| P2-1 | Wire `Shift+F9` or click on `+N more` to expand `_NextSection._expanded` reactive (currently dead code). Or delete the reactive. |
| P2-2 | When R2 left pane is open, render PlanPanel-expanded inside the pane and reduce the dock chip to 1 row permanently. |
| P2-3 | Replace `Text.from_markup` dead branch (line 167 `if False`) with actual styled output via a styled `Static` subclass. |
| P2-4 | Move ERROR/CANCELLED/SKIPPED separation: SKIPPED shouldn't share `✗` with ERROR — use `⊘` or `[skip]`. |
| P2-5 | Sparkline of cost-per-call (`▁▂▃█▂`) in chip when ≥5 done calls — htop-style at-a-glance cost shape. |

### 17. Alternative patterns considered

- **Inline progress in ToolPanel header (no PlanPanel at all).** Each ToolPanel gets a `(3 of 12)` micro-badge. Pros: zero extra real estate, no duplication. Cons: loses Next visibility, loses turn-level cost rollup. **Recommend as a complement, not replacement.**
- **Minimap (right gutter).** Already exists for browse mode (BrowseMinimap). Extend it with running/done glyphs in the gutter. Pros: zero horizontal jitter, no dock real estate. Cons: only useful while scrolling. **Worth prototyping for P2.**
- **Overlay on demand (F9 opens a modal queue).** Pros: zero ambient cost, focus-mode friendly. Cons: hides Next from peripheral vision, defeats the orientation goal. **Reject** — orientation is the whole point; ambient is required.
- **Status-bar-only.** Single line in `StatusBar`: `▶ bash · 3 next · 7 done · $0.12`. Pros: minimal. Cons: loses Next list (which is the only truly additive info). **Hybrid recommendation: this IS the chip form** — the chip should live *inside* StatusBar rather than being its own dock strip when collapsed, eliminating the strip entirely until the user expands. This is the single biggest layout win available.

---

## Deferred / out of scope

- The `parent_tool_call_id` / `depth` fields on `PlannedCall` (Phase 4 nesting) are mostly unused — `update_calls` honors `depth` for indentation but no producer sets `depth > 0`. Tied to M1 nested agent tree work; revisit when that integrates.
- Per-skin tuning of `$plan-now-fg` across all 6 skins after P1-4 lands.
- Accessibility-mode glyphs (`_accessibility_mode()`) are good but not validated against actual screen-reader output.
- The `HermesApp.plan-active ThinkingWidget.--active` cascade (`hermes.tcss:234`) suppresses Thinking when plan is active — interaction with ThinkingWidget v2's substates is not audited here.

---

**Verdict (1 sentence):** Keep PlanPanel, kill the Done section, default to chip, fix the 1Hz tick — the widget is one focused refactor away from being indispensable, but as currently shipped it taxes more viewport than it earns.
