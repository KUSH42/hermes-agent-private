# TUI Visual Concepts — Brainstorm

**Date:** 2026-10-10
**Status:** BRAINSTORM (not a spec; nothing here is approved or scheduled)
**Companion:** `tui-animation-novel-techniques.md` (2026-04-11; 6 techniques, 0 implemented, see audit in that session)

**Scope.** Ideas for the Textual harness that are not in the companion doc and that no library ships ready-made. Each entry names the existing surface it hooks into, so the cost estimate is honest. Surfaces referenced:

| Surface | Module |
|---|---|
| Braille overlay engines | `hermes_cli/tui/anim_engines/` (`_flow`, `_geometric`, `_helix`, `_organic`, `_special`, `_composite`), `drawbraille_overlay.py`, `braille_canvas.py` |
| Stream pacing | `character_pacer.py`, `services/stream_ingress.py`, `widgets/_stream_effect.py` |
| Motion/spinner | `services/motion.py`, `services/spinner.py` |
| Chrome | `widgets/status_bar.py`, `widgets/nameplate.py`, `widgets/input_legend_bar.py`, `widgets/turn_warning_banner.py` |
| Tool blocks | `tool_blocks/`, `tool_panel/`, `body_renderers/` (3-axis PHASE×KIND×DENSITY, `docs/concept.md`) |
| Plan | `widgets/plan_panel.py`, `services/plan_sync.py` |
| Thinking | `widgets/thinking.py` |
| Startup | `tte_runner.py`, `widgets/startup_banner.py`, `_banner_geo_cache.py` |
| Skins | `skins/{cyberpunk,dracula,gruvbox,nord}`, `DESIGN.md` component vars |

Cost legend: **S** ≤ 60 LOC, **M** 60–250 LOC, **L** > 250 LOC or new widget + tests. "Deps" is "none" unless stated.

Ranking at the end.

---

## A. Agent-state feedback (the harness "breathes")

### A1. Token-rate waveform in StatusBar
A 12–20 cell sparkline (`▁▂▃▄▅▆▇█`) of tokens/sec over the last N seconds. Flat line = model stalled; spikes = bursts.
- **Hook:** `stream_ingress.py` already counts chunks; expose a ring buffer of per-250 ms token counts; `status_bar.py` renders it.
- **Value:** Converts an invisible fact (is the model still producing?) into a glanceable shape. Pairs with the existing stall-level microcopy.
- **Cost:** S.

### A2. Heartbeat pulse on the nameplate
The nameplate border or the agent glyph brightens and dims on a slow sine (period 2.4 s) while the agent is running; stops dead on idle; doubles tempo while a tool runs.
- **Hook:** `nameplate.py` + `services/motion.py` timer; colour via `lerp_color` (see memory `feedback_lerp_color_exact_endpoint`).
- **Value:** Peripheral-vision "alive" signal with zero text.
- **Cost:** S.

### A3. Thinking-depth thermometer
While the model is in the thinking phase, a 1-cell-wide vertical bar at the left edge of the thinking widget fills upward with thinking tokens. Fill colour shifts cool→warm as it fills. Resets on answer start.
- **Hook:** `widgets/thinking.py`; token count already arrives through the thinking stream.
- **Value:** Makes "how hard is it thinking" legible without exposing the content.
- **Cost:** S–M.

### A4. Turn timeline strip
A single-row strip under the input: one cell per second of the current turn, coloured by phase (thinking / streaming / tool / waiting on user). Reads like a flame graph of the turn.
- **Hook:** new 1-row widget; phases from `services/tools.py` PHASE transitions + stream events.
- **Value:** Instant answer to "where did the last 40 s go?"
- **Cost:** M.

### A5. Error "shockwave"
On a tool error, a one-shot ring expands outward from the failing tool block across the overlay layer (3–4 frames, braille), then the block header settles into the error colour.
- **Hook:** `anim_engines/_geometric.py` ring primitive on `drawbraille_overlay.py`; trigger from `services/feedback.py` error path.
- **Value:** Directs the eye to the failure point in a long transcript.
- **Cost:** M.

### A6. Idle drift
After 90 s with no activity, the braille overlay fades in a slow, low-contrast ambient engine (`_organic` or `_flow`) at 10 % alpha. Any keypress fades it out in 300 ms.
- **Hook:** existing engine registry; `anim_orchestrator.py` idle hook.
- **Value:** "Screensaver" for a tool that people leave open all day; also showcases the engines already written.
- **Cost:** S.

---

## B. Stream rendering

### B1. Decrypt-on-arrive prose — ALREADY SHIPPED (correction 2026-10-10)
`terminal.stream_effect.enabled: decrypt` exists (`hermes_cli/config.py:696`, `scramble_frames` default 14). Not a new idea. Remaining gap, if any: per-skin default (`x-hermes.stream_effect` already supported by `_stream_effect_cfg`), so the `cyberpunk` skin can set it today with no code change.
- **Cost:** 0 (skin YAML edit).

### B2. Trailing cursor comet — ALREADY SHIPPED (correction 2026-10-10)
`terminal.stream_effect.enabled: gradient_tail` with `length` (default 16) is this idea. The only unimplemented part is scaling `length` with token rate; see A1 for the rate source.
- **Cost:** S for the rate-scaled variant only.

### B3. Code block "compile" reveal
A fenced code block streams in plain monochrome; when the closing fence arrives, syntax colour sweeps top-to-bottom over 200 ms.
- **Hook:** `widgets/code_blocks.py` + `agent/rich_output.py` highlight path.
- **Value:** Visually marks "block complete and parseable" vs still streaming.
- **Cost:** M.

### B4. Diff ghosting
When a tool result is a diff, removed lines first appear in full, then slide/fade to the dim strikethrough style over 250 ms while added lines brighten.
- **Hook:** `body_renderers/` diff renderer, DENSITY axis. Cite `docs/concept.md` before touching.
- **Value:** Communicates change direction, not only colour.
- **Cost:** M.

### B5. Word-boundary pacing curves
Variable character delay by linguistic position: faster inside words, pause at commas, longer pause at sentence end, longest at paragraph. Different from the companion doc's "imperfection" idea: no typos, pure rhythm.
- **Hook:** `character_pacer.py` — the pacer is the single owner of delay; add a curve function.
- **Value:** Prose feels spoken, not printed. Cheap.
- **Cost:** S.

---

## C. Tool blocks and plan

### C1. Progress ring in the tool header
Collapsed tool blocks show a single-cell braille/quadrant ring (`◜◝◞◟` or 8-dot braille) that spins while running and fills to a solid dot on completion. Error = hollow ring in red.
- **Hook:** `tool_blocks/_header.py`; PHASE axis only, no vocabulary change.
- **Value:** Row-height status glyph that reads at any density.
- **Cost:** S.

### C2. Parallel tool lanes
When a batch of tools runs concurrently, render them as side-by-side lanes (like swim lanes) that collapse back into a vertical stack once all finish.
- **Hook:** `ToolGroup` / `PlanSyncBroker`; new layout mode in `tool_panel/`.
- **Value:** Makes concurrency visible; today a concurrent batch looks sequential.
- **Cost:** L. Likely a concept-doc clause → needs approval per `.claude/CLAUDE.md`.

### C3. Plan panel "connect the dots"
Plan steps are joined by a vertical line; the segment between the last done step and the active step animates (dash pattern advances 1 cell / 150 ms) like a loading rail.
- **Hook:** `widgets/plan_panel.py`.
- **Value:** Directional sense of progress through a plan.
- **Cost:** S.

### C4. Tool output "weight"
The block's left border thickness (`│`, `┃`, `█`) encodes output size (lines) on a log scale. Big dumps look heavy before you expand them.
- **Hook:** `tool_blocks/` border style; DENSITY axis.
- **Value:** Pre-attentive size cue; zero animation.
- **Cost:** S.

### C5. File-touch minimap
A narrow (3–4 cell) right-edge column that shows one dot per file the agent touched this session; dot brightens when a tool touches it again; click jumps to the last block for that file.
- **Hook:** new widget; data from tool call args in `services/tools.py`.
- **Value:** Session-level spatial memory of "what is being changed".
- **Cost:** L.

---

## D. Skins and ambience

### D1. Time-of-day skin drift
Background and accent tokens interpolate between a "day" and "night" variant of the active skin over the local clock (display layer only, per the UTC rule). Dracula at 14:00 is slightly lighter than at 02:00.
- **Hook:** `services/theme.py`; two token sets per skin in `DESIGN.md` component vars (see `feedback_skin_design_md_overrides_tcss` — edit both places).
- **Value:** Quiet, grown-up ambience. Nobody else does it in a TUI.
- **Cost:** M.

### D2. Thermal skin (activity heat)
Accent colour temperature follows recent activity: cool blue when idle, warm amber during heavy tool use, red briefly on errors. Decays with a 20 s half-life.
- **Hook:** `services/theme.py` + a scalar "heat" reactive fed by `services/tools.py`.
- **Value:** The whole UI becomes the status indicator.
- **Cost:** M.

### D3. Paper skin with ink bleed
Light background, dark serif-feel glyphs; newly streamed text starts at 60 % opacity and "dries" to full over 400 ms.
- **Hook:** new skin dir + `_stream_effect.py` opacity ramp.
- **Value:** A calm, non-hacker aesthetic; widens the audience.
- **Cost:** M.

### D4. Rain on the window
Ambient braille rain on the overlay layer, intensity tied to token rate (A1). Zero rain when idle.
- **Hook:** `anim_engines/_flow.py` already has flow primitives.
- **Value:** Ambient activity meter; cheap because the engine exists.
- **Cost:** S.

### D5. Skin crossfade
`/skin` switch interpolates every colour token over 400 ms instead of snapping. Textual has no CSS transitions (`feedback_wave2_gotchas`), so this is a manual timer over `COMPONENT_VAR_DEFAULTS`.
- **Hook:** `services/theme.py`.
- **Value:** Polish; also makes D1/D2 free because they need the same interpolator.
- **Cost:** M.

---

## E. Startup and session

### E1. Session resume "rewind"
On resuming a saved session, the last 10 lines of the transcript play in reverse-dim then forward-bright over 600 ms, like a tape rewinding to where you left off.
- **Hook:** `services/sessions.py` + `transcript/window.py`.
- **Value:** Orients the user to the resume point.
- **Cost:** M.

### E2. Banner handoff into nameplate
The startup TTE banner does not vanish; its title glyphs fly (3–4 frames, braille positions) into the nameplate location and shrink into the small logo.
- **Hook:** `tte_runner.py` final frame + `_banner_geo_cache.py` geometry + `drawbraille_overlay.py`.
- **Value:** Continuity between the splash and the working UI.
- **Cost:** L.

### E3. Model badge shimmer
When the model changes (`/model`), the model name in the status bar does one diagonal shimmer pass (TTE `highlight`-style but in Textual).
- **Hook:** `status_bar.py`; one-shot `set_interval`.
- **Value:** Confirms the switch without a toast.
- **Cost:** S.

### E4. Context-window tide
A thin bar whose fill shows context usage; near the limit the fill "laps" at the top edge with a 1-cell wave. Compaction empties it with a quick drain animation.
- **Hook:** `status_bar.py` or `input_legend_bar.py`; token counts from the agent loop.
- **Value:** The most important invisible number in an agent UI, made spatial.
- **Cost:** S–M.

---

## F. Input and interaction

### F1. Command palette with live ghost preview
As you type `/sk`, the first candidate's effect previews live (e.g. `/skin nord` tints the status bar for the duration of the hover). Escape reverts.
- **Hook:** `completion_overlay.py`, `_slash_suggest.py`.
- **Value:** Try-before-you-run for cosmetic commands.
- **Cost:** M.

### F2. Paste "drop" animation
A large paste appears as a compact chip that unfolds to its line count over 150 ms, instead of blasting 400 lines into the input.
- **Hook:** `services/input_population.py`, attachment/chip format (`chip_format.py`).
- **Value:** Keeps the composer stable on big pastes.
- **Cost:** M.

### F3. Interrupt recoil
On Ctrl-C mid-stream, the last streamed line shakes ±1 cell horizontally for 2 frames and the cursor comet (B2) snaps off.
- **Hook:** `_stream_effect.py`; `offset` style.
- **Value:** Tactile confirmation that the interrupt landed.
- **Cost:** S.

### F4. Focus "spotlight"
Only the focused pane is at full contrast; others dim 15 %. Moving focus slides the dim in 150 ms.
- **Hook:** `pane_container.py`; manual opacity ramp.
- **Value:** Multi-pane layouts stop competing for attention.
- **Cost:** S–M.

---

## G. Easter eggs (opt-in, `/fun` or hidden)

### G1. Konami skin
Key sequence toggles an unlisted skin with maximal effects (B1 + D4 + A2 all on).
- **Cost:** S once the parts exist.

### G2. `/dvd`
A bouncing logo on the overlay layer that changes colour when it hits a corner. Ends on any keypress.
- **Hook:** `anim_engines/_special.py`.
- **Cost:** S.

### G3. Birthday cake on session milestones
Every 100th tool call, a one-shot 3-frame braille cake with a flickering candle in the overlay corner.
- **Cost:** S.

### G4. Dot-matrix printer mode
Prose arrives one row at a time with a brief `▒` head-position bar sweeping left-to-right per row, and a faint ragged left margin. Pairs with D3.
- **Hook:** `_stream_effect.py`.
- **Cost:** M.

---

## H. Navigation, orientation, and input previews

These ten proposals add visual cues for reading and composing. Hooks are
candidate integration points; APIs and costs need verification before a spec.
The ranking below still covers the original ideas.

### H1. Unread activity fold

When you scroll away from live output, a folded-corner marker appears at the
bottom of the transcript. Its label counts new messages below the viewport.
Selecting the marker returns to live output and clears the count.

- **Hook:** `transcript/window.py`; viewport position and message arrivals.
- **Value:** Shows unseen activity while preserving your reading position.
- **Cost:** M.

### H2. Search constellation rail

Search matches appear as ticks along a narrow transcript rail. Nearby matches
form brighter clusters. The selected match uses a distinct bracket shape;
selecting a tick moves to that match.

- **Hook:** `transcript/window.py`; requires search results mapped to message
  positions and a new rail widget.
- **Value:** Shows where a topic recurs across a long conversation.
- **Cost:** L.

### H3. Soft-wrap seam marks

A faint gutter mark connects display rows that belong to one source line.
Actual newlines break the mark. Resizing the terminal redraws the marks from
the new wrapping without changing the source text.

- **Hook:** `widgets/code_blocks.py`; rendered-row to source-line mapping.
- **Value:** Distinguishes terminal wrapping from real newlines before copying.
- **Cost:** M.

### H4. Selection ruler

A small label beside selected text shows the selected line and character
counts. Endpoint brackets make the selection visible without relying on
colour. The label stays outside the selected text and never enters the copy.

- **Hook:** `transcript/window.py`; requires access to selection endpoints and
  selected source text.
- **Value:** Makes the size and boundaries of a copy operation visible.
- **Cost:** M.

### H5. Attachment scope lens

Focusing an attachment chip opens a compact preview above the composer.
For a text excerpt, a miniature page highlights the included line range.
Labels distinguish a whole file from an excerpt; unknown ranges stay explicit.

- **Hook:** `chip_format.py`, `services/input_population.py`; requires retained
  source-range metadata and a preview widget.
- **Value:** Shows exactly which part of a file the next prompt includes.
- **Cost:** L.

### H6. Queued prompt ribbon

If prompt queuing is available, pending prompts appear as numbered tabs above
the composer. The next prompt has a pointed leading edge. Expanding a tab
shows its text; dispatch removes that tab and renumbers the remaining tabs.

- **Hook:** Composer chrome near `widgets/input_legend_bar.py`; requires an
  authoritative prompt queue and dispatch events.
- **Value:** Makes pending input and its order visible during a running turn.
- **Cost:** L. Queue availability needs verification.

### H7. Conversation fork preview

Before branching from an earlier message, a compact Y-shaped diagram marks
the shared history and the proposed branch. The chosen message anchors the
split. Cancel closes the preview; confirmation delegates to the branch action.

- **Hook:** `services/sessions.py`, `transcript/window.py`; requires a branch
  action and stable message identifiers.
- **Value:** Makes the branch boundary clear before changing sessions.
- **Cost:** L. Branch support needs verification.

### H8. Resize anchor beacon

After terminal resizing reflows the transcript, a brief gutter bracket marks
the first previously visible source line. If that line cannot be restored,
the bracket marks its containing message. Text remains readable throughout.

- **Hook:** `transcript/window.py`; capture a source anchor before reflow and
  locate its display position afterward.
- **Value:** Helps you recover your reading position after a layout change.
- **Cost:** M.

### H9. Session fingerprint tile

Each session gets a small geometric tile beside its title. A deterministic
mapping from the session identifier produces the same pattern after resume.
Shape distinguishes tiles in monochrome; the title remains the primary label.

- **Hook:** `services/sessions.py`, `widgets/nameplate.py`; shared tile renderer
  for the session picker and active nameplate.
- **Value:** Helps distinguish sessions with similar titles at a glance.
- **Cost:** M. Patterns can collide, so tiles never replace session identifiers.

### H10. Code indentation contour

Faint vertical guides show indentation depth in completed code blocks.
Focusing a line brightens its containing indentation guide and dims deeper
guides. Blank lines preserve continuity where the surrounding indentation
agrees; guides stay outside copied source text.

- **Hook:** `widgets/code_blocks.py`; source indentation and focused-line state.
- **Value:** Helps trace nested code without adding line-by-line animation.
- **Cost:** M. Indentation is a visual cue, not a claim about parsed scope.

---

## Ranking

Scored on value to a daily user ÷ cost, and on whether the hook already exists.

| Rank | Idea | Why first |
|---|---|---|
| 1 | **E4 Context-window tide** | Most useful invisible number; S–M; status bar hook exists |
| 2 | **A1 Token-rate waveform** | Directly answers "is it stuck?"; S; ingress already counts |
| 3 | **C1 Progress ring in tool header** | PHASE-only, no concept-doc change; S |
| 4 | **B5 Word-boundary pacing** | Single owner (`character_pacer`); S; big feel-change |
| 5 | **D5 Skin crossfade** | Unlocks D1 and D2 for free |
| 6 | **A4 Turn timeline strip** | Debugging aid for slow turns; M |
| 7 | **D2 Thermal skin** | Whole-UI status; needs D5 |
| 8 | **A6 Idle drift** | Shows off engines already written; S |
| 9 | ~~B1 Decrypt-on-arrive~~ | Withdrawn 2026-10-10: already shipped as `stream_effect: decrypt`; enable per skin instead |
| 10 | **C3 Plan connect-the-dots** | S; plan panel feels alive |

Deferred: C2 (concept-doc approval, L), C5 (L), E2 (L), everything in G until the parts they reuse exist.

## Constraints every item must respect

- Overlay animations run through `drawbraille_overlay.py` / `anim_orchestrator.py`; no second frame scheduler.
- Any `set_interval` belongs to `managed_timer_mixin.py` lifecycle; cancel on unmount.
- Colour interpolation: one `lerp_color` owner; never reach the pure endpoint by `t=(phase+i/n)%1.0` (`feedback_lerp_color_exact_endpoint`).
- Skin colour tokens: edit `hermes.tcss` `$var` **and** `DESIGN.md` component vars (`feedback_skin_design_md_overrides_tcss`). Values must be bare hex (`reference_single_level_css_var`).
- Tool-block changes cite the specific `docs/concept.md` clause and the axis touched. New axis values or clauses need explicit approval.
- Stream-path changes must pass the exactly-once paragraph delivery and ISPD gates in `tests/tui/test_invariants.py`.
- After banner/skin/startup changes: `rm -rf ~/.cache/hermes/{tte,banner_geo,banner_data}` (`feedback_delete_startup_cache`).
- Every effect needs an off switch under the existing `/indicator`- or `/anim`-style config, and must be off when `tui_reduced_motion` (or equivalent) is set. Check whether such a key exists before adding one.
