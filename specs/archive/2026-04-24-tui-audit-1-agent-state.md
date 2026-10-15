# Hermes TUI — Audit 1: Agent State Communication

**Date:** 2026-04-24
**Branch:** feat/textual-migration
**Scope:** ThinkingWidget, PlanPanel, AssistantNameplate, StatusBar, HintBar, InputLegendBar, app reactives
**Question:** *When I look at the screen, do I always know what the agent is doing, how far along it is, and whether it succeeded?*

---

## Verdict

State communication is **rich but fragmented**. Three independent animation systems (ThinkingWidget pulse, AssistantNameplate sine-pulse, StatusBar `●` pulse) all signal "busy" simultaneously, while phase transitions (reasoning → streaming → tool exec → done) are not visually distinct from each other — only "running vs idle" is reliably encoded. Top strength: the StatusBar/HintBar streaming-suppression coordination (S0-D/S0-E) genuinely reduces noise during high-signal moments. Top weakness: there is no single, unambiguous answer to "what phase is the agent in *right now*" — the user must triangulate across nameplate + thinking widget + plan-panel chip + status `●` glyph.

---

## Issues

### P0 — Critical

**[A1] Phase ambiguity between reasoning, streaming, and tool execution**
- What: `agent_running` (true through entire turn) and `status_streaming` (true only during token flow) are the only two app-level booleans. There is no `status_phase` enum distinguishing reasoning / streaming-prose / tool-exec / waiting-for-tool-result. ThinkingWidget activates during reasoning *and* between tool calls; StatusBar shows `● running` for both; PlanPanel only marks RUNNING when a tool fires. A user staring at the screen during a 30-second reasoning pause vs a 30-second `Bash` execution sees the same UI.
- Why it matters: User cannot tell if "stuck" means "model is thinking hard" (wait), "tool is hung" (interrupt), or "the agent is between phases and quietly working" (wait). The interrupt decision depends on this.
- Suggested fix: Add `status_phase: reactive[Phase]` to `app.py` with values {REASONING, STREAMING, TOOL_EXEC, IDLE, ERROR}. ThinkingWidget label adapts (`Thinking…` vs `Running Bash…`), StatusBar `●` glyph swaps (`●`/`▶`/`⏵`), nameplate `_active_label` reflects current phase.

**[A2] Three pulse animations fight for the same signal**
- What: When agent is active (non-streaming): (1) AssistantNameplate runs `_render_active_pulse` sine wave on the name; (2) StatusBar runs `PulseMixin._pulse_t` lerp on the `●` glyph plus `shimmer_text` on the word "running"; (3) ThinkingWidget runs `_AnimSurface` braille animation + `_LabelLine` stream effect. All three animate at independent rates with different colors, all telling the user the same thing: "I'm alive."
- Why it matters: Visual noise dilutes signal. Three competing motions in the user's peripheral vision while they read output is fatiguing and conveys no extra information.
- Suggested fix: Designate ONE primary liveness indicator per phase. E.g. ThinkingWidget owns "reasoning", StatusBar `●` owns "tool-exec", nameplate pulse should fire only on phase *transitions* (200ms morph) not as continuous animation. At minimum, gate the nameplate pulse on `not thinking_widget.is_active` so they never both run.

**[A3] Error states are visually weak relative to running indicators**
- What: `status_error` renders as `⚠ {msg}` in `_err_color` at the right edge of StatusBar (status_bar.py:660). It competes with `● running` shimmer when both can show, and is a single dim-style line. Meanwhile, three pulse animations scream "alive" for normal operation. The asymmetry inverts importance: a healthy ping is louder than a failure.
- Why it matters: Errors are the moments where the user MUST take action; they should dominate not blend in.
- Suggested fix: When `status_error` is set: (a) freeze nameplate pulse, switch to `_NP_ERROR_COLOR` for ≥2s; (b) HintBar phase → `error` already exists — auto-route there on error set; (c) StatusBar should put the error LEFT-anchored not right-anchored when present.

### P1 — Important

**[A4] ThinkingWidget DEEP mode (5 rows) earns its weight only rarely**
- What: `_MODE_DIMS` allocates 5 rows (4 anim + 1 label) for DEEP. The mode is auto-demoted on `width < 70` → LINE and `width < 100` → COMPACT (thinking.py:347), so DEEP only appears on terminals ≥100 cols *and* user config opted-in. When it does appear, it consumes 5 lines of the output area for what is functionally identical state info to COMPACT (2 rows).
- Why it matters: Real estate cost is high; signal delta over COMPACT is zero (both say "thinking"). DEEP is essentially a decoration mode.
- Suggested fix: Either (a) reserve DEEP for `LONG_WAIT` substate (≥8s wait — actually earns the space because user is paying attention to the wait), auto-demoting back to COMPACT once streaming begins; or (b) gate DEEP behind explicit user opt-in (`/density deep` rather than config default), so it never surprises a user with collapsed output.

**[A5] PlanPanel chip semantics overlap StatusBar**
- What: Collapsed PlanPanel chip shows `Plan ▸ {pending}▸ {running}▶ {done}✓ {errors}✗ ${cost}`. StatusBar simultaneously shows `● running`. Both encode "is something running". Chip cost segment overlaps with what UsageOverlay shows. Chip exists only when planned_calls is non-empty — non-discoverable when empty (user doesn't know a Plan view exists).
- Why it matters: Two surfaces racing to summarize the same turn. PlanPanel's value-add (queue *order*, what's NEXT) is hidden in collapsed state, while its redundant counts dominate.
- Suggested fix: Collapsed chip should drop `running`/`done` counts (StatusBar `●` already covers running; done counts add noise) and keep only `Plan ▸ pending⏵ {next-tool-name}`. The next tool name is the unique-to-PlanPanel signal users want at a glance.

**[A6] AssistantNameplate idle shimmer competes with idle output**
- What: When agent is idle and user is reading prior output, the nameplate runs `_idle_fx` (default `shimmer`) at 20Hz on the name. Shimmer is designed to attract attention — but in idle state there is nothing to attend to.
- Why it matters: Focus economy. Idle UI should be quiet so the user can read or think; an animated agent name in peripheral vision is mildly hostile.
- Suggested fix: Idle effect should be `none` or `breathe` (very slow, sub-perceptual) by default. Reserve `shimmer` for explicit user opt-in. If retained, add a hard rule: nameplate stops animating if `cursor` has been still for >5s (user is reading, not interacting).

**[A7] Compaction bar urgency ramp lacks a "you should act now" signal**
- What: `_compaction_color` lerps green→yellow at 50–80%, yellow→red at 85–90%, red ≥91% (status_bar.py:687). At 91% the bar is full red but identical visually to 100%; user has no indication of "imminent" vs "now" boundary. No flash, no badge, no overlay nudge.
- Why it matters: Compaction is destructive (loses context). User wants to know *before* the threshold to potentially `/save` or summarize manually.
- Suggested fix: At ≥85% add a one-time HintBar flash ("Context 85% — `/compact` available") via FeedbackService. At ≥95% add a persistent `[!]` badge to the bar itself. Color alone is too low-bandwidth here.

**[A8] HintBar idle tips and StatusBar idle hint duplicate F1/help**
- What: HintBar idle phase shows `F1 help · ^F search · / cmd · @ path`. StatusBar idle right-side shows `F1 help · /commands` (status_bar.py:667). Same keys, different layouts, stacked rows.
- Why it matters: Visual repetition. User scans both, processes that they say the same thing, then learns to ignore one — usually the wrong one.
- Suggested fix: StatusBar should not render its own idle affordance hints — that is HintBar's job (S1-E partially addresses this for flash, but not for the idle case). Put model+context+session in StatusBar; ALL key hints in HintBar.

**[A9] `_substate` transitions in ThinkingWidget produce no visible label change**
- What: ThinkingWidget transitions STARTED→WORKING (0.5s) and WORKING→LONG_WAIT (`_cfg_long_wait_after_s`, default 8s). Only LONG_WAIT changes the label (`Thinking deeply… (12s)`). STARTED→WORKING is invisible to the user.
- Why it matters: D-2 swaps the effect (flash→breathe) on transition, but for a user who doesn't know about the substate, this is "the animation got a little calmer for no reason." Not load-bearing communication.
- Suggested fix: Either remove the STARTED substate entirely (start in WORKING) since it provides no observable signal to the user, or make STARTED briefly show "Connecting…" / "Reasoning…" before settling to "Thinking…". Code complexity (D-2 swap path) should match user-visible signal.

### P2 — Polish

**[A10] `_get_idle_tips` defined inside `__getattr__` is unreachable**
- What: status_bar.py:338 — `_get_idle_tips` returned via `__getattr__` lambda is dead code; nothing in the StatusBar render path calls it (idle right-side state is hardcoded to "F1 help · /commands").
- Why it matters: Dead code suggests a feature was intended (idle tips in StatusBar) and abandoned. Either ship it or delete it.
- Suggested fix: Delete the `__getattr__` block. If idle tips were intended, ship them via HintBar idle rotation (which already supports it).

**[A11] StatusBar order: model placement varies across width branches**
- What: `< 40` cols: `[YOLO] model · session · ctx`. `40–59`: `model · ▰ · ctx`. `≥60`: `▰▱ · % · ctx · model · session`. Model jumps from leftmost to right-of-center as terminal widens.
- Why it matters: Inconsistent eye-target. Users develop muscle memory for "model is on the left" and then it moves.
- Suggested fix: Pick model placement once (left, after YOLO stripe) and keep it across all width branches. Compaction bar moves into/out of the line; model anchors.

**[A12] InputLegendBar ghost-text legend never displays**
- What: `LEGENDS["ghost"]` is defined but no caller passes mode `"ghost"` (`grep show_legend\("ghost"` returns nothing). Ghost text completion has no legend hint despite Tab-to-accept being non-obvious.
- Why it matters: Incomplete affordance — the spec mentioned ghost text but the legend wiring was never finished.
- Suggested fix: Wire `_AutocompleteMixin` to call `show_legend("ghost")` on first ghost-text frame in a session and `hide_legend()` on accept/dismiss.

**[A13] PlanPanel `_BudgetSection` 5s show-after-turn is fragile**
- What: `_refresh_budget_visibility` shows budget for 5s after turn ends, then auto-hides. If user collapses the panel during that window, behavior is correct but the auto-hide timer keeps running and would re-hide if re-expanded. Race not severe but produces brief flicker.
- Why it matters: Minor visual jank.
- Suggested fix: Tie budget visibility to `_collapsed` reactive only; show budget whenever expanded AND not actively running. Drop the 5s auto-hide — let user explicitly collapse to dismiss.

**[A14] ThinkingWidget `--reserved` 1-row hold can persist beyond first chunk**
- What: After deactivate, `--reserved` class is added and `clear_reserve()` should fire on first streamed chunk. But `clear_reserve` is gated on `app.__class__.__name__ == "HermesApp"`, and there's no fallback if streaming never produces a chunk (e.g., turn ends with only tool calls, no prose).
- Why it matters: Empty 1-row gap above input area until next turn.
- Suggested fix: Add a 2s fallback timer in `_do_hide` that calls `clear_reserve()` if not already cleared.

**[A15] Compaction bar percent text disappears at 0%**
- What: `if _pct_enabled and (progress > 0 or not _mockish(app))` — percent text suppressed at exactly 0. Reasonable, but the bar itself still renders 10 empty cells (`▱▱▱▱▱▱▱▱▱▱`), which looks broken without the `0%` label.
- Why it matters: Empty bar looks like a loading state, not a "0% used" state.
- Suggested fix: When `progress == 0`, suppress the bar entirely (just show `ctx · model …`). Bar appears once usage > 0.

---

## Themes

- **PHASE-LEGIBILITY** (A1, A9): No discrete phase model; substates exist in code but not on screen.
- **REDUNDANT-LIVENESS** (A2, A5, A6, A8): Multiple widgets redundantly signal "alive"; idle competes for attention.
- **ERROR-PROMINENCE** (A3, A7): Failure and high-stakes thresholds are visually weaker than healthy operation.
- **REAL-ESTATE-WASTE** (A4, A14, A15): Modes/reservations consume rows without proportional signal.
- **LAYOUT-CONSISTENCY** (A11): Same field reorders across width branches.
- **INCOMPLETE-WIRING** (A10, A12, A13): Defined-but-unused code paths suggest abandoned features.

---

## Quick Wins (< 1 day each)

- Delete dead `_get_idle_tips` block in StatusBar (A10).
- Wire `InputLegendBar.show_legend("ghost")` from `_AutocompleteMixin` (A12).
- Suppress compaction bar entirely at 0% (A15).
- Add 2s fallback `clear_reserve()` in ThinkingWidget._do_hide (A14).
- Suppress StatusBar idle "F1 help · /commands" when HintBar shows the same (A8 — extends S1-E coverage).
- Default `nameplate_idle_effect` to `none` or `breathe` (A6).
- Pin model to one position across width branches (A11).
- Add `[!]` badge + 1-shot HintBar flash at compaction ≥85% (A7).

## Bigger Bets (architectural)

- **Add `status_phase` enum** to app reactives (A1). Refactor ThinkingWidget label, StatusBar `●` glyph, and AssistantNameplate `_active_label` to read from it. This is the single most valuable change in this audit — it gives the user one canonical answer to "what's happening now" instead of three approximations.
- **Designate one primary liveness indicator per phase** (A2). Mute the others (or downgrade to transition-only). Likely requires rethinking ThinkingWidget vs nameplate roles — they were built independently and overlap.
- **Error-state takeover** (A3). When `status_error` set, freeze pulse, route HintBar to `error` phase automatically, swap nameplate color, optionally dim everything else to half-opacity. Treat errors as the screen's primary subject.
- **Collapse PlanPanel chip semantics** (A5). Drop running/done counts (already in StatusBar); keep next-tool-name as the unique signal. Possibly merge PlanPanel chip and StatusBar into one row at narrow widths.
