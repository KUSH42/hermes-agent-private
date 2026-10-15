# TUI Audit 4 — Overlays, Navigation & Information Architecture

**Date:** 2026-04-24
**Scope:** ConfigOverlay, InterruptOverlay, HelpOverlay / UsageOverlay / CommandsOverlay / WorkspaceOverlay, SessionOverlay, ToolPanelHelpOverlay, BrowseMinimap, PaneManager, PaneContainer, global trigger/binding map.
**Files read:** `overlays/config.py`, `overlays/interrupt.py`, `overlays/reference.py`, `overlays/_legacy.py`, `browse_minimap.py`, `pane_manager.py`, `widgets/pane_container.py`, `app.py` BINDINGS, `services/keys.py` (browse activation).

---

## Verdict

Overlay consolidation (R3) is a real win — 12 legacy widgets collapsed into 3 canonical shells (ConfigOverlay, InterruptOverlay, ReferenceModal family) with consistent `--visible` / Esc / focus-return semantics. But the **trigger surface is fractured**: browse mode has no visible binding (activates only via Escape-on-empty-input), F3/F4 are unbound, `Ctrl+B` actually opens the animation config, and overlay hotkeys are split across F-keys, Ctrl-chords, and slash commands with no discoverable index. InterruptOverlay carries too much variant logic for a single widget and its 7 kinds have inconsistent resolution contracts (Enter-vs-accelerator, countdown-vs-no-countdown, diff-vs-no-diff).

---

## Issues

### P0 — Critical

**[TRIGGER-01] Browse mode has no discoverable keybinding**
- What: `services/keys.py:305` activates `browse_mode=True` on Escape when input is empty and no overlay/agent is running. No `Ctrl+B`, no F-key, no slash command. `Ctrl+B` is bound to `open_anim_config` (`app.py:272`). HelpOverlay does not surface an "Escape to browse" hint.
- Why it matters: The entire browse subsystem (BrowseMinimap, Alt+↑↓ turn jump, `{`/`}` code-block jump, `[`/`]` any-block jump) is gated behind an invisible side-effect of the most commonly-pressed cancel key. A user who never accidentally hits Esc-on-empty never discovers this mode.
- Suggested fix: Add `Binding("ctrl+b", "toggle_browse_mode", "Browse", show=True)` as the canonical trigger; remap anim-config to `Ctrl+Shift+A` only (which already exists at `app.py:271`). Show "Esc on empty input also enters browse" in HelpOverlay.

**[TRIGGER-02] F3/F4 unbound despite being documented as Commands/Workspace triggers**
- What: Shared audit context states "F1=help, F2=usage, F3=commands, F4=workspace". `app.py` BINDINGS only bind F1, F2, F5–F9, F12. F3 and F4 have no BINDINGS entry. CommandsOverlay opens only via `/commands`; WorkspaceOverlay via `w` / `/workspace` (see `reference.py:622` comment).
- Why it matters: Two of the four reference overlays lack any function-key shortcut, forcing slash-command discovery. A user scanning F-keys finds a hole in the sequence and assumes Commands/Workspace don't exist as overlays.
- Suggested fix: Bind `f3→show_commands`, `f4→show_workspace` in `app.py`. Keep slash triggers. Update HelpOverlay copy.

**[INTR-01] InterruptOverlay countdown bar implies time pressure when no action is required to proceed safely**
- What: `overlays/interrupt.py:447-511` auto-resolves any payload with `countdown_s > 0` to `""` (cancelled) on expiry. For APPROVAL kind, "cancel on timeout" is the **deny** path. Border escalates to `--urgency-danger` at ≤3s regardless of payload urgency (`interrupt.py:453-455`).
- Why it matters: Time pressure on approval prompts trains users to slam Enter rather than read diffs — the exact opposite of what an approval gate should cultivate. A user returning to the terminal after a meeting finds the agent "denied" its own write because the countdown expired.
- Suggested fix: Remove default countdown for APPROVAL and SUDO. Keep countdown only for CLARIFY where the user's non-response is itself an answer ("skip clarification"). Make "timeout → deny" an explicit server-side policy, not a UI behavior.

**[INTR-02] Diff panel focus contract unclear — Enter ambiguous between diff-scroll and choice-confirm**
- What: `_render_approval` (`interrupt.py:570`) mounts `CopyableRichLog#approval-diff` and then `Static#approval-choices`. Hint says `[Tab] scroll diff · [Enter] confirm selection`. `confirm_choice()` (`interrupt.py:949`) fires on Enter regardless of which child has focus. The diff pane is `can_focus` via CopyableRichLog but there's no visible focus ring (only `border: tall $accent 80%` when focused per `interrupt.py:184`).
- Why it matters: If a user Tabs into the diff to scroll and presses Enter to scroll-forward (normal RichLog behavior expectation), they accept the currently-highlighted choice, which can be a destructive `always` after A-2's double-Enter guard is cleared.
- Suggested fix: Route Enter through the overlay's `on_key` and only fire `confirm_choice()` when focus is on the choice row or the overlay itself, not on the diff pane. Add a visible "[diff focus]" chip in countdown strip when diff holds focus.

---

### P1 — Important

**[CONFIG-01] 7-tab ConfigOverlay mixes cosmetic and behavioral settings at the same level**
- What: Tab order `model / skin / syntax / options / reasoning / verbose / yolo` (`overlays/config.py:41-49`). YOLO (disables all approval prompts — a safety-critical toggle) shares tab weight with "cursor colour" and "spinner glyph".
- Why it matters: Visual hierarchy implies equal frequency/risk. YOLO and reasoning depth are high-stakes; skin/syntax/options are cosmetic. No separator or grouping.
- Suggested fix: Split into two sections via a divider tab or color-coded tab headers: **Behavior** (model, reasoning, verbose, YOLO) | **Appearance** (skin, syntax, options). YOLO tab already gets `--yolo-active` subtitle chip; promote that to tab badge.

**[CONFIG-02] Skin live-preview reverts on Esc but persists on OptionList selection — no "try this" affordance**
- What: `_take_skin_snapshot` (`config.py:418`) captures CSS vars; `_revert_skin_preview_if_any` restores on Esc. But `_confirm_skin` (`config.py:585`) immediately writes config and takes a fresh snapshot, so there's no hover-preview: the only way to sample a skin is to commit and then revert by picking another.
- Why it matters: With 10+ skins, users cycle-commit until they find one they like; every commit writes to disk. No keyboard affordance to preview-highlight without committing.
- Suggested fix: Add preview-on-highlight via `OptionList.OptionHighlighted` — load skin but don't save config. Only `_confirm_skin` (Enter) persists. Snapshot revert on Esc already exists.

**[INTR-03] InterruptOverlay at 998 lines conflates 7 variant renderers with queue, countdown, focus, and persistence logic**
- What: Single widget handles clarify/approval/sudo/secret/undo/new-session/merge-confirm with per-kind `_render_*` + per-kind `on_button_pressed` branches + per-kind `on_key` accelerators + shared queue + countdown + A-2 destructive guard + G-1 Enter-block + C-1 preempt snapshot.
- Why it matters: Every new interrupt type touches all five subsystems. The existing code has 4 letter-coded patches (A-2, B-1, C-1/2/3, E-1, F-2, G-1) — a signal that the container is straining against its own abstractions.
- Suggested fix: Extract `_InterruptRenderer` protocol (one class per kind, each with `render(body)`, `resolve_key(key) -> str|None`, `on_button(btn_id) -> str|None`). Keep InterruptOverlay as the chrome + queue + countdown owner. Tests per-renderer become trivially unit-testable.

**[INTR-04] NEW_SESSION and MERGE_CONFIRM don't belong in "InterruptOverlay"**
- What: Both are user-initiated flows (user pressed a button) — they have `countdown_s=None` specifically because there's no agent-side blocker (`interrupt.py:21-24`). They happen to be modal forms, not agent interrupts.
- Why it matters: Category conflation inflates the overlay, drives the 998-line size, and makes the contract "InterruptOverlay = agent-blocked" untrue.
- Suggested fix: Split into `SessionFlowOverlay` (NEW_SESSION, MERGE_CONFIRM, future: checkpoint restore) using the same chrome base. InterruptOverlay stays strictly agent-blocked (clarify/approval/sudo/secret/undo).

**[REF-01] UsageOverlay sparkline has no axis, no time labels, no actionable threshold**
- What: `_build_sparkline` (`reference.py:272`) draws an 8-level sparkline from `session_turn_token_log[-40:]`. No x-axis labels, no y-axis values, no annotation of the context-window threshold (where the compaction-bar in StatusBar turns yellow/red).
- Why it matters: A rising sparkline with no reference line tells the user "tokens went up" but not "you're at 82% of the window". The StatusBar compaction bar already communicates this more actionably; the overlay sparkline is decorative.
- Suggested fix: Overlay the context-window fill percentage as a horizontal dashed line over the sparkline with a `%used` label. Or drop the sparkline and show the last 10 turns as `turn N: 3.2k` rows.

**[REF-02] WorkspaceOverlay "Sessions" tab duplicates SessionOverlay**
- What: `WorkspaceOverlay` has a `ws-sessions-pane` that mounts `_SessionsTab` (`reference.py:637`). `SessionOverlay` (`_legacy.py:68`) is a separate widget opened by `Ctrl+Shift+H` / `/sessions`. Both list sessions; both support resume.
- Why it matters: Two paths to the same data with different affordances (SessionOverlay has ↑↓/Enter navigation; the Workspace tab version uses `_SessionsTab`'s buttons). Users can't predict which one their muscle memory will reach for.
- Suggested fix: Delete the sessions tab from WorkspaceOverlay. Keep SessionOverlay as canonical. Workspace = git + files + context only.

**[BROWSE-01] BrowseMinimap uses 1-cell column with single-width glyphs — anchor type collisions in dense output**
- What: `browse_minimap.py:38` renders one glyph per viewport row. `band = max(1, virtual_h // vh)` (line 59) — if 500 lines of output, each row represents ~15 content rows. Multiple anchors in the same band collapse to the first match.
- Why it matters: A turn containing 3 tool blocks + 2 code blocks appears as a single glyph. The minimap undersells the structure it claims to expose.
- Suggested fix: Composite glyph when multiple anchor types in same band (e.g. `▣` → `▦` for "tool+code"), OR widen to 2 cells (current `dock: right width: 1` allows). Add a "density" hover-hint.

**[PANE-01] 3-pane mode has a right pane with no content**
- What: Shared context: "Left pane: PlanPanel. Center: OutputPanel + input. Right: context panel (stub)." `pane_manager.py` allocates width (`THREE_RIGHT_W=24`, `THREE_WIDE_RIGHT_W=32`) but no host content is specified.
- Why it matters: Users who enable `display.layout=v2` lose 24–32 cells of horizontal center space to an empty pane. The SNR is negative.
- Suggested fix: Until the right pane has content, force `_right_collapsed=True` when v2 activates (or hide it). Don't expose v2 as a user option until the right pane fills.

**[TRIGGER-03] Overlay trigger surface has no single discoverable index**
- What: HelpOverlay (F1) shows slash commands only. Keybinding list is elsewhere (ToolPanelHelpOverlay, KeymapOverlay in `_legacy.py`). Pane keys F5–F9, Ctrl+[/], Ctrl+\ only live in BINDINGS and are `show=False`.
- Why it matters: A user looking for "how do I see all shortcuts" finds a command list, not a key-map. There is no single page.
- Suggested fix: Merge keybindings into HelpOverlay as a second section ("Keyboard") or add a tab. Replace F1's current HelpOverlay with a 2-tab Reference: `Commands | Keys`. Remove KeymapOverlay from `_legacy.py` once merged.

---

### P2 — Polish

**[CONFIG-03] Syntax tab fixture is static Python — doesn't reflect user's last-edited language**
- What: `_refresh_syntax_tab` (`config.py:485`) sets `FIXTURE_CODE` (a fibonacci snippet, `_legacy.py:350`).
- Why it matters: A JS/Go/Rust developer evaluates syntax themes against a language they don't use.
- Suggested fix: Use the filetype of the last file the agent wrote to, fallback to Python.

**[CONFIG-04] Reasoning tab button bar can wrap on narrow terminals, losing the "selected" primary variant**
- What: 6 buttons in a `Horizontal` (`config.py:172-175`). No explicit wrap handling. At width 40 cells, `none low minimal medium high xhigh` spans >40.
- Suggested fix: Use an OptionList like model/skin/verbose tabs for consistency.

**[INTR-05] Countdown bar for SUDO/SECRET doesn't make sense — there's no "timeout = deny"**
- What: SUDO/SECRET variants accept text input. `on_input_submitted` resolves. If countdown expires, `_tick_countdown` calls `dismiss_current("")` (empty value).
- Why it matters: A sudo prompt that auto-cancels feels like the UI abandoning the user mid-entry.
- Suggested fix: Remove countdown for SUDO/SECRET. Pair with [INTR-01].

**[INTR-06] `_flash_replace_border` uses a fixed 0.3s timer — no reduced-motion guard**
- What: `interrupt.py:830`. No `self.app.reduced_motion` check.
- Why it matters: Users with `HERMES_REDUCED_MOTION` still see the flash.
- Suggested fix: Guard with reduced-motion reactive.

**[REF-03] HelpOverlay `q` binding `priority=False` is fragile**
- What: `reference.py:127-129` — `q` dismisses when overlay focused but inserts when search input focused. Works only because Binding priority drops below Input key handling.
- Why it matters: If someone adds a `priority=True` `q` binding elsewhere, filtering breaks silently.
- Suggested fix: Explicit: override `on_key` in HelpOverlay, check `self.focused is not search_input`.

**[PANE-02] PaneContainer has a no-op `compose()` with unreachable yield**
- What: `pane_container.py:29-31` — `return` then `yield` to satisfy ComposeResult.
- Why it matters: Trivial smell — compose returning immediately is clearer as `compose = None` or dropping the method.
- Suggested fix: Remove the method; `Widget`'s default compose does nothing.

**[BROWSE-02] BrowseMinimap style uses hard-coded `"cyan"` string, ignoring skin**
- What: `browse_minimap.py:71` — `Style(color="cyan")`.
- Why it matters: Skin theming doesn't cover this widget. On light/sepia skins, cyan reads wrong.
- Suggested fix: Pull color from `$accent` via `get_css_variables()`.

**[SESS-01] SessionOverlay relative-time `rel` not localized, truncates at weeks**
- What: `_legacy.py:256-266` — `1w ago`, `2w ago`, nothing beyond.
- Why it matters: A 3-month-old session shows as "13w ago".
- Suggested fix: After 8 weeks, switch to `YYYY-MM-DD`.

**[TRIGGER-04] `Ctrl+B` bound to `open_anim_config` — not a mainline feature, stealing high-value chord**
- What: `app.py:272` binds Ctrl+B to anim config. There's already `Ctrl+Shift+A` for the same action (line 271).
- Why it matters: Ctrl+B is universally "bold" / "browse" / "back" muscle-memory. Using it for an animation config picker is a waste.
- Suggested fix: Remove Ctrl+B from anim-config. Reuse for browse (see [TRIGGER-01]).

**[IA-01] Vertical stacking: InputLegendBar above HermesInput, HintBar below, StatusBar bottom — 3 thin chrome rows compete**
- What: Chrome stack from bottom: `StatusBar | HintBar | HermesInput | InputLegendBar`. Each is 1 row.
- Why it matters: 4 rows of chrome is a lot when input is idle; eye bounces between them. Legend/Hint sometimes show overlapping info (e.g., mode + rev-search strip).
- Suggested fix: Merge InputLegendBar into HermesInput's placeholder slot (legend renders inside the input when idle, disappears on type). Keep StatusBar + HintBar only.

---

## Themes

1. **Trigger surface fragmentation** — Browse mode invisible, F3/F4 unbound, Ctrl+B mis-assigned, no single keybinding index. [TRIGGER-01/02/03/04]
2. **InterruptOverlay gigantism** — 998-line single widget carrying 7 variants + queue + countdown + guards; session-flow kinds don't belong. [INTR-01/02/03/04/05/06]
3. **ConfigOverlay grouping** — cosmetic and behavioral settings at same tab weight; no preview-without-commit for skins. [CONFIG-01/02/03/04]
4. **Pane layout premature** — v2 flag ships a 3-pane layout with an empty right pane. [PANE-01/02]
5. **Redundant session surfaces** — WorkspaceOverlay duplicates SessionOverlay content. [REF-02]
6. **Information-architecture density at bottom** — 4 rows of chrome compete during idle. [IA-01]
7. **Minimap and theming polish** — single-cell minimap collisions, hard-coded colors. [BROWSE-01/02]

---

## Quick Wins (< 1 day)

- Bind `f3→show_commands`, `f4→show_workspace`, `ctrl+b→toggle_browse_mode`. Move anim-config off Ctrl+B. [TRIGGER-01/02/04]
- Remove the countdown for SUDO/SECRET and APPROVAL; keep it only for CLARIFY. [INTR-01/05]
- Hide right pane until it has content (force `_right_collapsed=True` when v2 active). [PANE-01]
- Add skin preview-on-highlight (commit only on Enter). [CONFIG-02]
- Delete sessions tab from WorkspaceOverlay. [REF-02]
- Add `$accent` color to BrowseMinimap instead of hard-coded cyan. [BROWSE-02]
- Reduced-motion guard on `_flash_replace_border`. [INTR-06]
- Remove no-op `PaneContainer.compose`. [PANE-02]

## Bigger Bets (architectural / multi-day)

- Extract per-kind `_InterruptRenderer` classes; split InterruptOverlay into agent-interrupt vs session-flow overlays. [INTR-03/04]
- Rework HelpOverlay into 2-tab `Commands | Keys` reference; retire KeymapOverlay from `_legacy.py`. Single source of truth for discoverable triggers. [TRIGGER-03]
- Widen BrowseMinimap to 2 cells, add density glyphs, replace "first-match-wins" band logic with composite rendering. [BROWSE-01]
- Merge InputLegendBar into HermesInput's idle placeholder; collapse chrome stack to 3 rows. [IA-01]
- Finish right-pane content (context: git diff preview? tool history? task list?) before promoting layout v2 out of flag-gating.
- Group ConfigOverlay tabs by risk/frequency; promote YOLO-active state to tab-level badge. [CONFIG-01]
