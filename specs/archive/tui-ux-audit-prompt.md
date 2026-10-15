# Hermes Agent TUI — UX/Design Audit Prompt

## How to Use This

Run **4 separate Opus audits** — one per section below. Each is scoped tightly enough to go deep without losing focus. Do not merge them into one session; each audit should have access to the relevant source files only.

Recommended order: **Audit 1 → 2 → 3 → 4**. Later audits build on earlier findings but can be run independently.

Each audit should produce:
- A numbered issue list (P0/P1/P2 severity)
- Theme groupings (3–8 themes per audit)
- A 1–3 sentence summary verdict
- A short list of "quick wins" (< 1 day each) vs "bigger bets" (architectural)

---

## Shared Context (read before every audit)

**What this is:** A terminal UI for an AI coding agent, built with Textual 8.2.3. Users run the agent, watch it think/work, review tool call results, and submit follow-up prompts. The primary workflows are:

1. Submit a prompt → watch agent stream reasoning + tool calls → review output → submit again
2. Review/approve agent actions (file writes, shell commands) via interrupt overlays
3. Browse completed turns (scroll back, jump between turns/code blocks)
4. Configure the agent (model, skin, reasoning, YOLO mode)

**The user is usually watching the agent work**, not actively typing. The input area is idle most of the time.

**Key components by area:**

| Area | Files |
|---|---|
| Output stream | `widgets/message_panel.py`, `widgets/prose.py` |
| Tool calls | `tool_blocks/_block.py`, `tool_blocks/_header.py`, `tool_blocks/_shared.py`, `tool_blocks/_streaming.py`, `tool_panel.py`, `child_panel.py`, `sub_agent_panel.py` |
| Agent state | `widgets/thinking.py`, `widgets/plan_panel.py`, `widgets/__init__.py` (AssistantNameplate) |
| Bottom chrome | `widgets/status_bar.py` (StatusBar + HintBar), `widgets/input_legend_bar.py` |
| Input | `input/widget.py`, `input/_history.py`, `input/_autocomplete.py`, `completion_overlay.py`, `completion_list.py` |
| Overlays | `overlays/config.py`, `overlays/interrupt.py`, `overlays/reference.py`, `overlays/_legacy.py` |
| Layout | `app.py`, `pane_manager.py`, `widgets/pane_container.py` |
| Browse | `browse_minimap.py`, `_browse_types.py` |
| Animations | `drawbraille_overlay.py`, `anim_engines.py`, `widgets/thinking.py` |
| Skins | `theme_manager.py`, `skin_engine.py`, `skins/` |

**Evaluation lenses to apply in every audit:**

1. **Signal-to-noise** — Does every pixel earn its place? Is the user shown what they need, when they need it?
2. **State legibility** — Can a user quickly answer: "What is the agent doing right now? Did it succeed? Did it fail?"
3. **Affordance clarity** — Are available actions discoverable? Is it obvious what's interactive?
4. **Consistency** — Do similar things look and behave the same way?
5. **Progressive disclosure** — Is detail available on demand without cluttering the idle state?
6. **Error recoverability** — When things go wrong, does the UI help the user understand why and what to do?
7. **Focus economy** — Does the UI fight for attention at the wrong times? Does it go quiet when the user needs to think?

---

## Audit 1: Agent State Communication

**Question to answer:** *When I look at the screen, do I always know what the agent is doing, how far along it is, and whether it succeeded?*

**Read these files:**
- `hermes_cli/tui/widgets/thinking.py` — ThinkingWidget (the animated "thinking" indicator)
- `hermes_cli/tui/widgets/plan_panel.py` — PlanPanel (shows planned/running/done tool calls)
- `hermes_cli/tui/widgets/__init__.py` — AssistantNameplate (the name widget with pulse animation)
- `hermes_cli/tui/widgets/status_bar.py` — StatusBar + HintBar (bottom chrome)
- `hermes_cli/tui/widgets/input_legend_bar.py` — InputLegendBar
- `hermes_cli/tui/app.py` — reactives: `agent_running`, `status_streaming`, `status_error`, `status_model`, `status_compaction_progress`, `plan_panel_collapsed`, `compact`

**Specific things to audit:**

1. **Turn lifecycle communication** — What does the UI show in each phase: (a) agent is reasoning/thinking, (b) agent is streaming a response, (c) agent is executing a tool call, (d) agent finished successfully, (e) agent hit an error? Is each phase visually distinct? Are any phases ambiguous?

2. **ThinkingWidget modes** — There are 5 modes: OFF/LINE/COMPACT/DEFAULT/DEEP. Is the visual weight of each appropriate? Does the DEEP mode (5 rows, full animation) earn that much real estate? When does it appear vs COMPACT (2 rows)?

3. **PlanPanel** — It shows the queue of planned tool calls with NOW/NEXT sections. It defaults to collapsed (1 row chip). Evaluate: (a) Is the chip form informative enough? (b) Does expanding it compete with the output stream? (c) Is the placement (docked bottom) right? (d) Does it feel like a planning tool or just noise?

4. **AssistantNameplate** — Shows the agent name with an animated pulse while active, shimmer while idle. Evaluate: (a) Is "the name animates = busy" intuitive? (b) Does the shimmer in idle state draw attention unnecessarily? (c) Is it positioned correctly relative to the output stream?

5. **StatusBar information hierarchy** — Left-to-right: YOLO stripe | compaction bar (10 cells) | model name | breadcrumb (file offscreen) | session count | state (idle tip vs Esc interrupt). Evaluate whether this ordering matches user priority. What's most important when the agent is running? When it's idle?

6. **HintBar coordination** — HintBar shows context-sensitive hints (key bindings, flash feedback). It goes quiet during streaming. Does the coordination between HintBar idle tips and StatusBar feel coherent, or do they feel like two separate systems that happen to coexist?

7. **Compaction progress indicator** — A 10-cell bar fills as context approaches limit. Evaluate whether the visual urgency ramp (green→yellow→red) communicates the right level of alarm at each threshold.

8. **Error state** — `status_error` populates a field that shows in StatusBar and as the input placeholder. Does the error message get appropriate prominence without being alarming for recoverable errors?

---

## Audit 2: Tool Call Surface

**Question to answer:** *When I look at a completed tool call, do I immediately understand what it did, whether it succeeded, and what matters about the result?*

**Read these files:**
- `hermes_cli/tui/tool_blocks/_header.py` — ToolHeader (the single-row summary line for each tool call)
- `hermes_cli/tui/tool_blocks/_block.py` — ToolBlock, StreamingToolBlock
- `hermes_cli/tui/tool_blocks/_shared.py` — OmissionBar
- `hermes_cli/tui/tool_panel.py` — ToolPanel (container: header + footer + body)
- `hermes_cli/tui/child_panel.py` — ChildPanel (nested tool calls inside a sub-agent)
- `hermes_cli/tui/sub_agent_panel.py` — SubAgentPanel (groups child calls under an agent node)
- `hermes_cli/tui/tool_result_parse.py` — ResultSummaryV4 (what gets surfaced in the header)
- `hermes_cli/tui/body_renderers/` — all body renderers (diff, shell, search, code, etc.)

**Specific things to audit:**

1. **Header information density** — The ToolHeader `_render_v4` method assembles segments with a `_DROP_ORDER` for narrow terminals. Segments include: tool icon, tool name, category chip, primary hero (key result), diff stats, stderr warning, exit code, duration, linecount, flash feedback, chevron. Evaluate: (a) Is the default collapsed view (single row) enough to understand success/failure and key result? (b) Is the drop order correct — what should survive when the terminal is narrow?

2. **Collapsed vs expanded** — Tool calls are collapsed by default after completion. Evaluate the collapsed header as a summary token: does the icon + hero + chip communicate what users need to decide whether to expand? Are there tool categories where collapsed headers are consistently uninformative?

3. **Error presentation** — Error tool calls show `_error_kind` chip, stderr tail, remediation hint (truncated to 28 chars), and exit code. Evaluate the completeness of this: does a user know what went wrong and what to try next without expanding?

4. **Body renderers** — There are specialized renderers for: diff, shell output, search results, code, JSON, logs, tables. Evaluate: (a) Are the renderers visually consistent with each other? (b) Does the richness of the rendered body match the importance of the tool? (c) Are there tool types where the renderer is clearly wrong or absent (falls back to plain text)?

5. **OmissionBar** — When tool output exceeds ~200 lines, an OmissionBar appears with `[show all]` / `[reset]` / `[more ▸]` (advanced). Evaluate: (a) Is the "80% cap = show bottom bar" threshold right? (b) Is the button layout discoverable? (c) Does the `[more ▸]` panel feel natural or buried?

6. **SubAgentPanel nesting** — Sub-agent calls are grouped under a `SubAgentPanel` with a `SubAgentHeader`. Child panels indent with `├─` / `└─` connectors. Evaluate: (a) Does the tree structure scale visually when there are 3+ levels? (b) Does the aggregate header (calls/errors/duration) give a useful summary of the sub-agent's work? (c) Is the collapse/expand of the sub-agent tree intuitive?

7. **Streaming vs completed** — During streaming, a `StreamingToolBlock` shows live body output with a `ToolPendingLine` spinner. On completion, it becomes a `ToolBlock` with a `ToolPanel`. Evaluate whether the transition between these states is smooth or jarring. Does the user lose their scroll position? Does the header change in a disorienting way?

8. **FooterPane** — Expanded tool blocks show a `FooterPane` with action chips: copy, open, edit, rerun, retry, and context-specific ones. Evaluate: (a) Are the right actions available for each tool category? (b) Is the chip layout readable? (c) Do the actions feel discoverable vs buried?

---

## Audit 3: Input & Completion Experience

**Question to answer:** *Is submitting a prompt, navigating history, and using completions as frictionless as a well-designed terminal tool?*

**Read these files:**
- `hermes_cli/tui/input/widget.py` — HermesInput (the main input widget, ~900 lines)
- `hermes_cli/tui/input/_history.py` — _HistoryMixin (rev-search, history nav)
- `hermes_cli/tui/input/_autocomplete.py` — _AutocompleteMixin (ghost text, completion acceptance)
- `hermes_cli/tui/input/_path_completion.py` — _PathCompletionMixin
- `hermes_cli/tui/completion_overlay.py` — CompletionOverlay (the floating completion list)
- `hermes_cli/tui/completion_list.py` — VirtualCompletionList
- `hermes_cli/tui/widgets/input_legend_bar.py` — InputLegendBar (contextual legend strip above input)

**Specific things to audit:**

1. **Mode legibility** — The input has 4 distinct modes: normal, bash (`!` prefix), rev-search (Ctrl+R), and completion-active. Each mode changes the chevron glyph/color and the InputLegendBar. Evaluate: (a) Is the mode transition obvious to a first-time user? (b) Is the chevron glyph the right affordance for mode identity? (c) Does the InputLegendBar help or create visual noise at the wrong moments?

2. **Bash passthrough UX** — `!cmd` runs a shell command and streams output into a `BashOutputBlock`. Evaluate: (a) Is `!` as the bash trigger discoverable? (b) Does the BashOutputBlock feel integrated into the output stream or tacked on? (c) Is the Ctrl+C kill behavior clear?

3. **Completion overlay** — The completion list floats above the input area with file paths, slash commands, and @ mentions. Evaluate: (a) Does it appear at the right time (not too eagerly, not too late)? (b) Is the highlighted candidate clear? (c) Is the preview panel (right side) useful or a distraction? (d) Does Enter-to-accept feel natural given that Enter normally submits?

4. **Rev-search** — Ctrl+R activates incremental history search (bash-style). The InputLegendBar shows a strip. Evaluate: (a) Is the UX competitive with bash Ctrl+R? (b) Is the exit behavior (Enter submits match, Esc restores) intuitive? (c) Is cycling (Ctrl+R again = next match) obvious?

5. **History navigation** — Up/down arrow navigates history. Draft stash preserves uncommitted text. Evaluate: (a) Is the up/down behavior consistent with expectations from bash/zsh? (b) Is the draft restore behavior when pressing down past the end surprising or helpful? (c) Does `_history_idx` reset correctly when the user edits a recalled entry?

6. **Error-aware placeholder** — When `status_error` is set, the placeholder shows `Error: <snippet>… (Esc to clear)`. Evaluate: (a) Is this placement right — placeholder vs a dedicated error banner? (b) Is it clear that Esc clears the error?

7. **Locked input** — During agent runs with certain states (undo, approval), the input is disabled (`self.disabled = True`) with a `--locked` CSS class. Evaluate: (a) Is the locked visual state unambiguous? (b) Is it clear *why* input is locked and what to do?

8. **Ghost text / autocomplete** — Inline ghost text suggests completions. Tab accepts. Evaluate: (a) Is ghost text visible enough without distracting from typed text? (b) Is the Tab-to-accept UX obvious? (c) Does ghost text appear at the right frequency (not for 1-char input)?

---

## Audit 4: Overlays, Navigation & Information Architecture

**Question to answer:** *Is the overall screen organization coherent? Do overlays interrupt without distracting? Can I find anything?*

**Read these files:**
- `hermes_cli/tui/overlays/config.py` — ConfigOverlay (7-tab: Model/Skin/Syntax/Options/Reasoning/Verbose/YOLO)
- `hermes_cli/tui/overlays/interrupt.py` — InterruptOverlay (approval/clarify/sudo/secret/undo)
- `hermes_cli/tui/overlays/reference.py` — HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay
- `hermes_cli/tui/overlays/_legacy.py` — SessionOverlay, HistorySearchOverlay, CompletionOverlay, KeymapOverlay, ToolsScreen
- `hermes_cli/tui/browse_minimap.py` — BrowseMinimap (gutter pips for navigation anchors)
- `hermes_cli/tui/pane_manager.py` — PaneManager (3-pane layout: left/center/right)
- `hermes_cli/tui/widgets/pane_container.py` — PaneContainer

**Specific things to audit:**

1. **ConfigOverlay (7 tabs)** — Replaces 5 separate picker overlays. Houses model selection, skin picker, syntax theme, options (cursor/anim/bold/spinner), reasoning depth, verbose mode, YOLO confirm. Evaluate: (a) Is 7 tabs the right number, or should some tabs be merged/split? (b) Is the tab ordering right? (c) Do the tabs feel like they belong together, or is this a junk drawer? (d) Is there a visual hierarchy between "frequent settings" (model, skin) and "rare settings" (YOLO)?

2. **InterruptOverlay** — A single overlay handles: clarify questions, file/command write approval (with diff), sudo prompts, secret prompts, undo confirm, new session, merge confirm. It has a FIFO queue and countdown timers. Evaluate: (a) Does a single widget handling 7 interrupt kinds create visual ambiguity about what's being asked? (b) Is the countdown timer the right mechanism for time-sensitive prompts, or does it create anxiety? (c) Is the diff panel in the approval variant useful or overwhelming?

3. **Reference overlays** — HelpOverlay (keybindings + slash commands), UsageOverlay (token/cost chart + sparkline), CommandsOverlay (filterable slash command list), WorkspaceOverlay (git, files, context). Evaluate: (a) Is information distributed correctly between these 4 overlays? (b) Is WorkspaceOverlay a useful command hub or a dumping ground? (c) Does the UsageOverlay chart give actionable information?

4. **Browse mode** — Ctrl+B enters browse mode where the output is navigable with anchors (turns: Alt+↑↓, code blocks: {/}, any block: [/]). BrowseMinimap shows gutter pips. Evaluate: (a) Is the anchor navigation system discoverable? (b) Are the keybindings memorable? (c) Does the BrowseMinimap communicate the structure of the output or just add visual noise?

5. **3-pane layout (v2, flag-gated)** — Left pane: PlanPanel (planned tool calls). Center: OutputPanel + input. Right: context panel (stub). Evaluate from a conceptual standpoint: (a) Does putting PlanPanel in a left pane make sense compared to its current docked-bottom position? (b) What would go in the right pane that would make v2 layout worth switching to? (c) Is a 3-pane layout the right paradigm for an agent interface vs a single-column feed?

6. **Overall information architecture** — Map the full screen: bottom chrome (StatusBar + HintBar), input area (InputLegendBar + HermesInput), output stream (AssistantNameplate + MessagePanel + tool calls), PlanPanel, overlays. Evaluate: (a) Is the vertical stacking order correct? (b) Does the user's eye travel naturally between the areas that matter most during an active turn? (c) Does the idle state feel clean or cluttered?

7. **Overlay trigger consistency** — Some overlays open with slash commands (`/model`, `/skin`), some with F-keys (F1=help, F2=usage, F3=commands, F4=workspace), some with Ctrl+shortcuts. Evaluate: (a) Is the trigger mechanism consistent with the importance/frequency of each overlay? (b) Are there overlays with no keyboard shortcut that deserve one? (c) Are there shortcuts that are hard to discover?

8. **Skin / theming discoverability** — `/skin` opens the skin tab in ConfigOverlay. Users can install custom skins at `~/.hermes/skins/`. Evaluate: (a) Is it clear that custom skins exist and where they go? (b) Is the live preview in the skin picker accurate enough to make a good choice? (c) Does the 3-tab skin picker (Skin / Syntax / Options) correctly organize the theming concepts a user would think about?

---

## Output Format Instructions (for all 4 audits)

Structure your response as follows:

```
## Verdict
[2–3 sentences: overall state of this area, top strength, top weakness]

## Issues

### P0 — Critical (breaks core workflow or creates confusion)
**[THEME-NN] Title**
- What: ...
- Why it matters: ...
- Suggested fix: ...

### P1 — Important (friction, inconsistency, missing affordance)
...same structure...

### P2 — Polish (small improvements, minor inconsistencies)
...same structure...

## Themes
[Group issues into 3–8 named themes with a 1-line description each]

## Quick Wins (< 1 day)
- ...

## Bigger Bets (architectural / multi-day)
- ...
```

Severity guide:
- **P0**: A reasonable user would be confused, blocked, or misled
- **P1**: Creates friction, breaks expectations, or hides important information
- **P2**: Noticeable but not blocking; polish and consistency

Be specific about file locations and widget names when referencing issues. Avoid vague suggestions like "improve the UX" — every issue should name the exact component and describe the concrete change.
