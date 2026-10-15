# Hermes TUI Redesign v2 — Audit & Ranked Proposal

**Date:** 2026-04-22
**Scope:** Strategic audit of `hermes_cli/tui/` (~35 k LOC, 80 files) with a ranked list of redesigns for an agentic AI TUI.
**Non-goal:** Code. This document is design only. Each item is a candidate spec; none ship without explicit approval.

---

## 1. Where we actually are

Mature, dense, over-maintained. The numbers:

- **35 k LOC** across `hermes_cli/tui/`
- Biggest files: `drawille_overlay.py` 2.2 k, `app.py` 1.7 k, `tool_panel.py` 1.6 k, `response_flow.py` 1.3 k, `overlays.py` 1.8 k, `widgets/overlays.py` 1.3 k
- **10 app mixins**, 9 overlays, 26 anim engines, 4 browse anchor types, 3 body-renderer systems
- **3700+ tests** — any structural change is expensive
- Recent work (Passes 5 → 10 in 2 months): 100+ fixes, each small, cumulative patch velocity with no strategic consolidation

### What is genuinely good (keep)

- **Skin system** — two-layer, hot-reload, 47 component vars, bundled skins. No rewrite.
- **Parallel sessions** — worktree + process + `notify.sock`. Architecturally correct.
- **Tool classification + category-aware renderers** — `tool_category.py`, `tool_result_parse.py`, streaming + post-hoc renderers.
- **Reasoning panel + ThinkingWidget v2** — composable engines + effects, just landed, working.
- **Browse mode anchors** — good foundation even if UX is hidden.
- **Animation engine library** — 26 engines, perf-tuned, skin-aware. Entertaining rather than useful, but cheap to keep.

### What is weak for an *agentic* TUI

Three systemic problems and a bunch of local ones:

#### Systemic

**S1. No persistent plan / step surface.**
The agent emits tool calls; the UI shows them inline. There is no "what the agent plans to do next", no step queue, no budget projection. User cannot tell the difference between "still thinking, 2 more tools queued" and "done, waiting for input". `ThinkingWidget` is decorative — it does not expose the plan.

**S2. Single-column layout is wrong for agents.**
Chat TUIs evolved from REPLs: one column, input at bottom, output above. Agentic work has concurrent flows — prose, tool output, reasoning, plan, diff preview, sub-agent output. Today all of these stream into one column and collapse on each other. Sub-agent nesting (`SubAgentPanel` / `ChildPanel`) is a single-column workaround.

**S3. Modal fatigue.**
9 overlays, all pre-mounted, all `--visible`-toggled. `/skin`, `/model`, `/reasoning`, `/yolo`, `/verbose`, commands, sessions, workspace, usage, history search, approval, clarify, sudo, secret, undo. Each is its own widget class. Users cannot compare two overlays. Opening one hides the work.

**S4. Complexity debt, not feature debt.**
10 mixins on `HermesApp`, 50+ documented gotchas in the TUI skill, dozens of "must call X before Y" invariants. Symptoms: `_app_overlay_watchers.py` deleted mid-project, `tool_header_bar.py` / `result_pill.py` / `tool_panel_mini.py` deleted, `ResultSummary` / `ResultSummaryV4` merged. Pattern: every pass reveals that last pass made something redundant. No one has done a top-down rewrite because tests pin everything.

#### Local friction

**L1.** Input is a single-line `TextArea`-ish widget. Multi-step agent prompts benefit from a persistent scratchpad / draft area with history. Current history-search overlay is fine but expensive (Ctrl+R → overlay → type → Enter).

**L2.** Status bar is dense (bar+pct, ctx, model, session, active-file, compaction, errors). Narrow terminals truncate it in ways that hide important state (compaction progress, error chip).

**L3.** Tool block collapse is binary. Past redesigns (L0–L3, detail_level) were reverted to binary. User now has no "show only command + exit code, hide output" middle state — only fully collapsed or fully expanded.

**L4.** Browse mode (`[` `]` `{` `}` `Alt+↑↓`) is powerful but discoverable only via `/help`. No on-screen affordance that it exists. Minimap is on the right gutter but users don't know what pips mean without reading docs.

**L5.** Reasoning panel and prose panel are visually similar (gutter, `┊` or `|`). During reasoning → streaming transitions the eye does not know where it is.

**L6.** Approvals interrupt the whole screen. `once/session/always/deny` + inline diff is correct, but the rest of the agent's context above is frozen and cannot be referenced while deciding. No side-by-side.

**L7.** Session management buried. `SessionOverlay` is modal. User cannot see "3 sessions running, 2 waiting on input, 1 streaming" at a glance. `_SessionNotification` flashes then disappears.

**L8.** Input commands ≠ tool commands ≠ agent commands — all share `/`. `/density` changes TUI, `/compact` talks to the agent, `/model` changes config. User has to know which is which.

**L9.** Cost / token telemetry lives in `/usage` overlay. Not visible while working. During long turns the user cannot see "this turn has cost $0.12 so far" without opening the overlay.

**L10.** Undo affordances exist (`_run_rollback_sequence`) but are hidden. Nothing tells the user "you can undo the last 3 writes".

**L11.** Animation overlay (`DrawilleOverlay`, 26 engines, 2.2 k LOC) is decorative. Net cognitive load for an agentic tool. Keep it opt-in, make it off by default on first run, don't let it steal focus during serious work.

**L12.** `drawille_overlay.py` = 2206 lines, `overlays.py` = 1825, `widgets/overlays.py` = 1295, `tool_panel.py` = 1639, `tool_result_parse.py` = 1056. These files need splits before next feature lands.

---

## 2. Design principles for v2

1. **The agent is a process, not a chat partner.** The UI's job is to expose *state* (plan, budget, active tools, queued tools, diff queue, approval queue) — not only the conversation log.
2. **Keyboard-first, mouse-optional, modal-free.** Overlays are last resort. Prefer persistent surfaces you can glance at.
3. **Parallel views are normal.** Split panes, not overlays, are the default way to compare.
4. **Default to quiet.** Hide chrome; reveal on demand. Animations off by default.
5. **Everything is reversible.** Make undo visible and cheap. Diff before apply.
6. **Tests do not dictate design.** If 3700 tests pin the old design, the tests are wrong. Plan for test churn.

---

## 3. Ranked redesigns

Each item: **severity**, **effort**, **files touched**, **what ships**, **why**. Severity: H (ship-blocker for calling this "v2"), M (big gain, scoped), L (nice-to-have).

### R1 — Plan / Action Queue surface (H, 1–2 weeks)

**Files:** new `widgets/plan_panel.py`; hook into `_app_tool_rendering.py`, `_app_io.py`, `message_panel.py`. New reactive `planned_calls: reactive[list[PlannedCall]]` on `HermesApp`.

**What:** a left-side rail (collapsible) showing:
- **Now:** currently-executing tool, elapsed, cancel affordance
- **Next:** queued tool calls from the agent's most recent plan/batch
- **Done this turn:** compact list (tool name + ✓ / ✗ + duration)
- **Budget:** turn cost so far, token in/out, projected cost to plan completion

Agentic API (OpenAI, Anthropic, local models) already emits tool-call batches. Hermes already parses them. We just don't surface them.

**Why:** fixes S1 and L9. User stops wondering "is it stuck or working?". Replaces half the value of `ThinkingWidget` with something functional (keep the widget for micro-moments between calls).

**Risks:** widget space budget on narrow terminals; requires spec for "planned" vs "in-flight" states in the agent runtime.

---

### R2 — Panes layout (H, 2–3 weeks)

**Files:** `app.py` compose restructure; new `pane_manager.py`; `hermes.tcss` rework; every widget with `width: 1fr` assumptions needs review.

**What:** three-pane default layout:
```
┌─────────────┬──────────────────────────┬─────────────┐
│ Plan / Queue│         Output           │ Context /   │
│  (R1)       │ (prose + tool + reason)  │ Diff / Cost │
│  collapsible│                          │ collapsible │
├─────────────┴──────────────────────────┴─────────────┤
│               Input (multi-line)                      │
├───────────────────────────────────────────────────────┤
│ StatusBar · HintBar                                  │
└───────────────────────────────────────────────────────┘
```
- Both side panes hide below 120 cols (becomes today's single-column layout).
- `Ctrl+\` split output pane (per-session or per-agent comparisons).
- Side panes can host: plan (R1), diff queue (R6), sub-agent output, cost HUD, file tree, reasoning.
- Pane layouts saved per-session.

**Why:** fixes S2. Agentic work is inherently multi-stream; one column forces content to fight for space (sub-agent nesting, reasoning panel sliding around, approval widget swallowing screen).

**Risks:** large test churn, `SubAgentPanel` / `ChildPanel` may become unnecessary, responsive behavior non-trivial.

---

### R3 — Overlay system consolidation (H, 1 week)

**Files:** delete/merge from `overlays.py` + `widgets/overlays.py` (3.1 k LOC combined).

**What:**
- Collapse 5 picker overlays (`/model`, `/skin`, `/reasoning`, `/yolo`, `/verbose`) into **one `ConfigOverlay`** with a tabbed interface. `TabbedSkinOverlay` already proves the pattern; extend it.
- Merge `ClarifyOverlay` + `ApprovalWidget` + `SudoOverlay` + `SecretOverlay` + `UndoOverlay` into **one `InterruptOverlay`** — they are all "agent paused, needs a decision". Differ by payload type, not widget class.
- `CommandsOverlay` + `HelpOverlay` + `UsageOverlay` → right-pane contents (R2), not modals.
- `SessionOverlay` → top-bar dropdown + persistent session strip (see R7).

Target: 9 overlays → 2.

**Why:** fixes S3. Each overlay is ~200 LOC of nearly-identical scaffolding (show/hide/border-title/BINDINGS/escape-dismiss). The variety is payload, not UX.

**Risks:** tests for each overlay class need rewriting. Merge is structural, not cosmetic.

---

### R4 — Mixin → composition refactor (H, 1 week, test-heavy)

**Files:** `app.py` + all `_app_*.py` mixins → new `services/` subpackage.

**What:** `HermesApp` shrinks to DOM composition + event routing. Behaviors become plain classes the App instantiates and holds references to:

```python
class HermesApp(App):
    def __init__(self, ...):
        self.io = IOService(self)
        self.tools = ToolRenderingService(self)
        self.browse = BrowseService(self)
        self.sessions = SessionsService(self)
        self.theme = ThemeService(self)
        # etc.
```

10 mixins → 10 services. Each service gets its own test file. MRO stops being load-bearing.

**Why:** fixes S4. The 50+ "gotchas" in the TUI skill are overwhelmingly MRO / mixin-order / watcher-timing bugs. Services have explicit dependencies and explicit init order.

**Risks:** every test that patches at `hermes_cli.tui.app.X` breaks. Needs a migration pass over `tests/tui/`. Gains compound: future features stop needing to know MRO rules.

---

### R5 — Command palette (M, 3–4 days)

**Files:** new `widgets/command_palette.py`; `_app_key_handler.py` (bind `Ctrl+P`); merge `CommandsOverlay` + slash-command entry.

**What:** `Ctrl+P` opens a fuzzy-match palette over:
- All slash commands (from `_app_constants.py`)
- All file paths (`workspace_tracker.py`)
- All sessions
- Recent prompts from history
- Scroll-to-anchor targets (from browse anchors)

Everything reachable via one keystroke + type-ahead. Replaces:
- `/help`
- Ctrl+R history search
- File @-completion (keep inline as shortcut, but palette is the comprehensive path)
- Session switcher

**Why:** fixes L8 (user stops caring about `/` vs `@` vs `Ctrl+R`). Modern tool baseline (VS Code, Obsidian, nvim telescope, Zed).

**Risks:** needs good ranker; competes with existing completion widget; careful not to overload.

---

### R6 — Diff queue / staging surface (M, 1 week)

**Files:** new `widgets/diff_queue.py`; hook into `tools/file_tools.py` write approval path, `execute_code_block.py`.

**What:** every pending file write (approval or YOLO-applied within last N turns) appears in the right-pane diff queue with:
- path, line delta, time
- inline diff preview on focus
- `u` = undo this write
- `a` = amend (re-open approval with editable patch)
- `r` = revert multiple (select range)

**Why:** fixes L6 and L10. Agents that edit files at scale need an obvious "what did it do, can I unstick" surface. Today `_run_rollback_sequence` exists but is invisible.

**Risks:** needs a stable snapshot format (already partially in `_pending_edit_snapshots`); interacts with git state.

---

### R7 — Session strip + multi-session split (M, 1 week)

**Files:** new `widgets/session_strip.py`; extend `pane_manager.py` (R2) to host 2nd session output.

**What:**
- Top strip (1 row) with pills for each active session: name · agent-state (●thinking / ✎ writing / ⏸ waiting / ✗ error) · turn count.
- Click or `Ctrl+1..9` switches foreground session.
- `Ctrl+Shift+\` splits right pane with another session's output (read-only mirror).
- `_SessionNotification` flashes on pill, not in the output area.

**Why:** fixes L7. Parallel sessions are a first-class Hermes feature but the TUI barely admits they exist.

**Risks:** needs `HeadlessSession.tail_output()` API that blocks cleanly across processes; 2-pane session mirroring is cross-process.

---

### R8 — Quiet mode + reveal-on-demand (M, 3 days)

**Files:** `hermes.tcss` (large), `widgets/status_bar.py`, animation defaults in `drawille_overlay.py`.

**What:**
- Default TCSS theme: no animation overlay, no thinking-widget anim (line mode only), muted gutters, compact hints.
- `F10` cycles presence: `quiet` → `standard` → `rich` (animations, deep thinking widget, full hints, fps HUD).
- Save per-user in config.

**Why:** fixes L11. First-run experience today is loud; serious users silence most of it. Invert the default.

**Risks:** reduces demo value. Mitigate with `--demo` launch flag.

---

### R9 — Inline cost / token HUD in StatusBar (M, 2 days)

**Files:** `widgets/status_bar.py`, `_app_watchers.py`.

**What:** add a persistent cost segment: `$0.12 · 4.3k↑ 12.1k↓`. Click opens UsageOverlay. At narrow widths, drop session + model before cost (cost matters more than both when agent is running).

**Why:** fixes L9. Cost awareness during a turn is missing; only visible post-hoc in `/usage`.

**Risks:** minor — `agent.usage_pricing.estimate_usage_cost` already available.

---

### R10 — Tri-state tool block collapse (L, 2 days)

**Files:** `tool_panel.py`, `hermes.tcss`.

**What:** bring back *one* middle state: `collapsed` / `header-only` / `expanded`. Header-only shows command + exit + duration, hides body.

**Why:** L3 fix. Binary was over-corrected in Pass 10; everyone who actually reviews tool calls hits cases where they want "just the command line".

**Risks:** replaying the L0–L3 history. Constrain to **one** middle state, not four.

---

### R11 — Browse-mode discoverability (L, 2 days)

**Files:** `widgets/status_bar.py`, `browse_minimap.py`.

**What:**
- Persistent browse badge in StatusBar with current anchor type + position (`⏵ 4/12 tool`).
- First-run tooltip on first `PgUp`: "Press `[` `]` to jump anchors. `?` for all keys."
- Minimap legend on hover.

**Why:** fixes L4. Feature exists, no one finds it.

---

### R12 — Multi-line input with draft persistence (L, 3 days)

**Files:** `input/widget.py`, `input/_history.py`.

**What:**
- `Ctrl+E` opens current input in `$EDITOR` (nvim/vscode) for multi-line composition.
- Drafts auto-save to `~/.hermes/drafts/<session>.md` on every keystroke; restored on resume.
- `Alt+Enter` = newline; `Enter` = submit (keep current).

**Why:** fixes L1. Agentic prompts are often 100+ word specs; single-line edit is hostile.

**Risks:** editor launch needs `App.suspend()` dance, already proven by TTE runner.

---

### R13 — Reasoning pane separation (L, 2 days)

**Files:** widgets/message_panel.py, widgets/thinking.py.

**What:** in wide-layout (R2), reasoning goes to right pane, prose stays in center. In narrow layout, keep current inline display. Different visual language (e.g. reasoning in italic + dim + border-left dashed) per skin.

**Why:** fixes L5. Eye stops losing its place during reasoning↔prose streaming.

---

### R14 — Split oversized files (L, ongoing)

**Files:** `drawille_overlay.py` (2206) → `drawille_overlay/` subpkg (panel, config, gallery). `overlays.py` (1825) → `overlays/` subpkg. `tool_panel.py` (1639), `response_flow.py` (1256), `tool_result_parse.py` (1056) all candidate.

**Why:** S4 symptom. Pay down as part of R2/R3/R4, not in isolation.

---

## 4. Suggested sequencing (if you want a roadmap)

| Phase | Weeks | Contents | Gate |
|---|---|---|---|
| **Phase 1 — scaffolding** | 1 | R4 (mixin → services), R14 (splits needed for R2/R3) | tests green + import check |
| **Phase 2 — layout** | 2 | R2 (panes), R8 (quiet mode) | at least 3-pane mode works; fall-through to 1-col still works |
| **Phase 3 — surfaces** | 2 | R1 (plan panel), R6 (diff queue), R7 (session strip), R9 (cost HUD) | each surface hostable in a pane |
| **Phase 4 — entry points** | 1 | R3 (overlay consolidation), R5 (command palette) | old overlay IDs still resolve to new targets |
| **Phase 5 — polish** | 1 | R10 (tri-state), R11 (browse discover), R12 (multi-line), R13 (reasoning pane) | — |

Total: **7 weeks of focused work.** Every phase shippable standalone.

---

## 5. What NOT to do

- **Do not rewrite the skin system.** It is the one over-engineered thing that pays off.
- **Do not rewrite `ResponseFlowEngine`.** 1.2 k lines, 5 recent parser fixes, working. Extend via hooks if needed.
- **Do not add a tenth overlay.** Ship R3 first.
- **Do not add more animation engines.** 26 is already past the point of diminishing returns.
- **Do not ship "v2" as a big-bang branch.** Each R-item behind a config flag (`display.layout: "v1" | "v2"`) until R1–R7 are all in.

---

## 6. Open questions for the user

1. Priority axis: **capability** (R1, R2, R6 — agent-state visibility) or **ergonomics** (R3, R5, R8 — less modal, less noise)? Both matter; which first?
2. Is splitting sessions into parallel pane views (R7 split-mirror) valuable, or is the session strip alone enough?
3. Default to quiet (R8) or keep current default and add `--quiet`?
4. Is a `--demo` mode worth supporting, or drop animations entirely for a "serious" build?
5. Acceptable test-churn budget for R4 (mixin → services)? Expect 200–400 tests touched.

---

*End of proposal. No code written. Ready to spec any R-item in detail on request.*
