# Hermes TUI — Design & UX Deep Audit

**Date:** 2026-05-14
**Branch:** `feat/textual-migration`
**Working dir:** `/home/xush/.hermes/hermes-agent`
**Method:** Five parallel Opus audit agents, each scoped to a distinct TUI surface, with an explicit *design / UX* framing (architecture concerns were the prior 2026-05-02 audit and waves I–IV; this audit focuses on what the user sees and feels).

## Scope

| Pass | Surface | Audit focus |
|---|---|---|
| A | Composer / input / overlays | Discoverability, microcopy, ghost/assist preview, mode visibility, paste, overlay focus |
| B | Tool blocks + body renderers | Header glyphs/colors, kind/density grammar, error bodies, microcopy stalls, redundancy |
| C | Streaming / output pane / prose / thinking / nameplate | Typography rhythm, perceived liveness, indented-code, scroll badge, banner |
| D | Skin / theme / animation / banner / status | Palette parity, contrast, motion design, idle UI, brand presence |
| E | Cross-cutting design system | Glyph vocabulary, microcopy voice, color semantics, motion budget, time/size phrasing |

## Convergence verdict

Against the four-criterion definition of done in `.claude/CLAUDE.md`:

1. **Invariant gates green.** ✅ Presumed (last reported pass under Spec 25/26/27).
2. **Concept docs unchanged.** ⚠ Most findings are bug-fix class under `concept.md` v3.6 freeze; `composer-concept.md` has open drift entries (§9, §10, §12) that this audit re-surfaces.
3. **Targeted tests green per PR.** Not in scope here.
4. **Audit produces ≤3 MED, 0 HIGH.** ❌ **FAILING.** This audit produced **24 HIGH + 35 MED + 20 LOW = 79 findings** against the design surface. Net: TUI is correctness-converged but **design-system non-converged**.

The pattern: independent feature waves (I–IV) hardened behaviour without a parallel pass on the *visual vocabulary*. Glyph drift, microcopy voice drift, token-without-skin drift, and motion-without-budget drift dominate.

## Cross-cutting root causes (fix these and ~40% of the punch list collapses)

1. **No single glyph/grammar registry.** `constants.py` and `body_renderers/_grammar.py` both claim authority. Same concept renders with different codepoints across surfaces (`✕` vs `✗`, `▸` overloaded 4 ways). 86+ literal call-sites bypass both. → **DSR**.

2. **Token taxonomy advertises tiers that don't exist.** 7-way `tool-tier-*-accent` collapses to 2 colours in default skin; `thinking-chroma-*`, `rule-streaming-color`, `sub-agent-border`, `user-accent` defined in TCSS but absent from most skins' DESIGN.md — so theme swap leaves stale colour. → **TOK**.

3. **No microcopy style guide.** Flash hints, truncation chips, "ago" formatters, and warning prefixes each picked their own verb/voice. Three different sentences for "terminal too small"; four verbs for "output exceeded a bound"; two phrasings for "Ns ago". → **VOC**.

4. **No global motion arbiter.** `AnimOrchestrator` only manages drawbraille engines. Spinner, shimmer, blink cursor, TTE, crossfade, and pulse mixins each run independent timers. `reduced_motion` is honoured per call-site but not budgeted across the screen. → **MOT**.

5. **Skin tree forked silently.** Repo-root `skins/` shadows bundled `hermes_cli/skins/` for users running from the repo (4 themes visible instead of 11), and `tokyo-night/DESIGN.md` has *different* values in the two trees. → **SKN**.

6. **Redundant signal stacking inside one panel.** Shell tool shows exit state three times (header chip + `── exit N ──` rule + body `! ` gutter); empty results show both header `—` em-dash and body sentence. Each layer was added "for redundancy" without a single-source-of-truth pass. → **TBV**.

7. **Thinking + nameplate time-based instead of event-based.** "Connecting…" / decrypt animation play full duration regardless of first-token arrival or interrupt. → **STR**.

---

## Findings — Composer / Input / Overlays (pass A)

### HIGH

- **[HIGH] CMP-1 — Placeholder truncates mid-sigil at narrow widths.** `hermes_cli/tui/input/widget.py:153` — fixed 47-char `Type a message · @file · /cmd · $skill · !shell` clips to `… · /cm` under ~60 cols. The sigil list is the only discovery surface for `$skill`/`!shell`. → width-conditional placeholder; under 50 cols show `Type a message  ·  ? for help`. Concept-doc: composer-concept §MODE NORMAL — add width-conditional note.

- **[HIGH] CMP-2 — Skill picker references deleted `Alt+$` chord.** `overlays/skill_picker.py:41-45` docstring still mentions a trigger that composer-concept §10 closed on 2026-05-02. `trigger_source="prefix"` parameter has no `chord` caller. Drift → maintainer trap. → strip docstring, drop or hard-default the parameter.

- **[HIGH] CMP-3 — Completion overlay subtitle and legend bar contradict each other.** `completion_overlay.py:166` shows `↑↓ select · Tab accept · Esc close`; `widgets/input_legend_bar.py:40` shows `@file · Tab accept · Enter accept · Esc cancel`. Different verbs ("close" vs "cancel"), `Enter` missing from one, `↑↓` from the other. → pick the legend as truth, delete subtitle (or have subtitle read from same data).

- **[HIGH] CMP-4 — `_set_input_locked(False)` clobbers external `disabled=True`.** `input/widget.py:302-329`. Lock-on stashes prior state, lock-off unconditionally sets `disabled=False`. Future external-disable paths break silently. → stash `_pre_lock_disabled`, restore on lock-off.

- **[HIGH] CMP-5 — `update_suggestion()` hides mode legend on every non-ghost keystroke.** `input/_history.py:384-420` calls `_hide_ghost_legend` which unconditionally hides; during BASH mode this visibly flickers the `shell mode · …` legend on each typed char. → check `legend.has_class("--legend-ghost")` before hiding, or restore via `_sync_legend_to_mode`.

### MED

- **[MED] CMP-6 — Skill picker empty-state has no path forward; "no description" looks like real description.** `overlays/skill_picker.py:198, 209, 230`. → Empty state → `No skills installed — see /help skills`; missing desc → italic `(undocumented)`.

- **[MED] CMP-7 — Did-you-mean hint races user backspace.** `input/_autocomplete.py:128-138` re-fires per fragment with no debounce; flash appears mid-deletion. → debounce 400-600ms.

- **[MED] CMP-8 — ERROR_FLASH truncates at 40 chars with no recovery.** `input/widget.py:292-294`. → either route full text to a timed hint or add `Ctrl+E` to dump.

- **[MED] CMP-9 — Rev-search has no match counter.** `input/_history.py:287-320`; composer-concept drift §12 already names this. → render `reverse-i-search: git_  (3/5)`.

- **[MED] CMP-10 — Big-paste hint informative but not actionable.** `services/feedback.py:468-482`. → over 500 chars, add `· Ctrl+Z to undo` and bump to 3s.

- **[MED] CMP-11 — Any leading `!` enters BASH mode silently; recovery is `Ctrl+C` which wipes input.** `widget.py:771-774`; composer-concept drift §9. → require `!` + word char; first-entry hint says `Backspace exits shell mode`.

### LOW

- **[LOW] CMP-12** — `_key_color()` fallback uses literal `#5f87d7`, doesn't refresh on skin change. `widgets/input_legend_bar.py:52,60`.
- **[LOW] CMP-13** — SkillPickerOverlay has no `border_subtitle`. `overlays/skill_picker.py:144`.
- **[LOW] CMP-14** — CompletionOverlay has no settling animation on first-batch arrival; shimmer cuts hard.
- **[LOW] CMP-15** — `Ctrl+U/Ctrl+K` killing bindings have no legend/help entry. `widget.py:106-107`.
- **[LOW] CMP-16** — HelpOverlay filter Input shows no empty-state. `overlays/reference.py:215-224`.
- **[LOW] CMP-17** — `_completion_hint` reactive is written by `_path_completion` but has no consumer.

---

## Findings — Tool Blocks + Body Renderers (pass B)

### HIGH

- **[HIGH] TB-1 — `kind_icon` vocabulary mixes opaque shapes, ASCII text, and emoji.** `body_renderers/{fallback,browser_console,browser_snapshot,browser_navigate,log,code,json,table,shell,diff,empty}.py` — `⬜`, `⬛`, `📸`, `🌐`, `📋`, `&lt;>`, `{}`, `⊞`, `$`, `±`, `○`. `⬜` vs `⬛` are visually identical without color; `&lt;>` vs `{}` collide at small sizes. → pick one family, centralise in `_grammar.py KIND_ICONS`. Concept: bug-fix class.

- **[HIGH] TB-2 — Streaming kind-hint chip covers only DIFF/JSON/CODE.** `tool_blocks/_header.py:212-221`. Classifier already emits TABLE/LOG/SEARCH hints with no header chip. → add the three.

- **[HIGH] TB-3 — Browser action body shows verb but not element.** `body_renderers/browser_navigate.py:133-140` — `target = data.get("element") or data.get("ref") or …` — opaque `ref=e23` wins over the human label. → prefer `element`, dim `(ref=…)` as suffix.

- **[HIGH] TB-4 — Stall escalation (SOFT/LIKELY/DEAD) has identical header glyph.** Microcopy escalates `⚠ stalled?` → `⚠ likely failed` → `✕ no response`, but the header gutter stays at `◌` for all three. → tier the glyph with the level.

- **[HIGH] TB-5 — Snapshot truncation message identical for text vs tree but counts different units.** `body_renderers/browser_snapshot.py:96, 165`. → render `… N hidden (M visible)` with shape annotation.

- **[HIGH] TB-6 — Shell exit state rendered three times.** Header `exit 1` chip + body `── exit 1 ──` rule + body `! ` stderr gutter. Conversely `exit 0` chip is suppressed when a hero text exists — silent success indistinguishable from "no exit code captured". → drop the body rule when chip exists; always emit quiet `ok 0` chip when explicit.

### MED

- **[MED] TB-7 — Diff summary format diverges across density tiers** (`3 files · +12/-4` vs `3 file(s) · +12 −4`). `body_renderers/diff.py:545-553`. → single format; only whitespace differs by tier.
- **[MED] TB-8 — `as json` (override) and `~json` (prediction) look identical** — both dim italic, no visual disambiguation. `_header.py:508-522`. → bracket the override `[as json]` in accent; prediction stays bare `~`.
- **[MED] TB-9 — TurnWarningBanner has no count and no jump-to-block affordance.** `widgets/turn_warning_banner.py:16`. → `⚠ N tool(s) produced no output · press w to focus`.
- **[MED] TB-10 — JSON truncation cuts mid-structure without indicator.** `body_renderers/fallback.py:47-49`. → tag truncation line with bracket-depth state.
- **[MED] TB-11 — Empty result emits both header `—` em-dash and body sentence.** `_header.py:434-436` + `body_renderers/empty.py:14-22`. → header keeps icon only; body sentence owns text.
- **[MED] TB-12 — Diff hunk affordances embedded in body summary** (`(c to copy · space to expand)` per hunk × N). `body_renderers/diff.py:188-191, 319-321`. → global hint row already covers this; drop inline.
- **[MED] TB-13 — Browser console `level:7` left-pads "warning" to zero spaces** while siblings get 3-4. `body_renderers/browser_console.py:76`. → bump to `:8` or icon-only.

### LOW

- **[LOW] TB-14 — MCP server identifier falls back to tool name** when `parts < 3`. `streaming_microcopy.py:202-209`.
- **[LOW] TB-15 — `trace queued` chip uses warning color, confusable with stall.** `_header.py:533-536`.
- **[LOW] TB-16 — Accessible mode swaps glyphs but keeps color attribution** — collapses on 8-color terminals. `_header.py:330-336`.

---

## Findings — Streaming / Output Pane / Prose / Thinking / Nameplate (pass C)

### HIGH

- **[HIGH] STR-1 — Thinking widget "Connecting…" expires on wall-clock, not first token.** `widgets/thinking.py:950-952, 915`. On fast turns the label flips before the user reads it; on slow turns "Connecting…" disappears with no real liveness. → gate on `_last_token_time is not None`.

- **[HIGH] STR-2 — "↓ scrolled" badge has no count and is fed by streaming chunks only.** `widgets/output_panel.py:682, 273`. Tool-panel mounts, plan updates, banners don't increment. User sees "↓ scrolled" forever with no count. → tie counter to MessagePanel/ToolPanel mount events.

- **[HIGH] STR-3 — Nameplate decrypt animation runs full 5s even when streaming has already started.** `widgets/nameplate.py:520, 412, 249`. `transition_to_active` only acts on IDLE/MORPH_TO_IDLE; STARTUP keeps ticking. → snap STARTUP → IDLE on first `transition_to_active`.

- **[HIGH] STR-4 — Indented-code detection requires preceding blank line.** `response_flow.py:1437-1446` — `Here is the function:\n    def foo():` renders the function as prose, not code. → also accept previous line ending in `:` via the existing `_is_code_intro_label` predicate.

- **[HIGH] STR-5 — Thinking shimmer never reaches the skin's accent color.** `streaming_microcopy.py:71-77` — lerp endpoint never hit due to `(t + i/n) % 1.0` aliasing. Known pitfall (`feedback_lerp_color_exact_endpoint`). → boost to endpoint when within ε of 1.0.

### MED

- **[MED] STR-6 — `flush_live` reserve-clear timer not cancelable on rapid retry.** `widgets/output_panel.py:419-424`. Phantom row above next prose. → track timer; cancel-and-restart.
- **[MED] STR-7 — Stall + microcopy + elapsed wrap awkwardly on narrow.** `streaming_microcopy.py:135-141`. Orphaned `12s` on its own row. → width-aware truncation.
- **[MED] STR-8 — Section-rule blank-line injection drops via dedup; flag never resets.** `response_flow.py:912-924`. → set flag only on successful commit.
- **[MED] STR-9 — Emoji-suffix late update triggers full prose-log rewrite.** `response_flow.py:1020-1026, 1793`. → short-circuit when `new_text.plain == self._log_plains[idx]`; batch.
- **[MED] STR-10 — TurnWarningBanner never auto-removes.** `widgets/output_panel.py:331-347`. Stacks across turns. → nest inside MessagePanel or remove on next-turn signal.
- **[MED] STR-11 — Thinking auto-demote ignores resize after activate.** `widgets/thinking.py:530-534`. Wide terminal narrows mid-turn → DEFAULT eats viewport. → re-run `_resolve_mode` on `on_resize`.
- **[MED] STR-12 — Inline math regex too strict; simple `$E=mc^2$` not recognised.** `response_flow.py:1582-1583, 162`. → also accept `^`/`_` operators in body.
- **[MED] STR-13 — Nameplate accent doesn't re-resolve to tool category on transition.** `widgets/nameplate.py:256-267`. → optional `tier=` on `transition_to_active`.

### LOW

- **[LOW] STR-14 — Image bar shimmer ignores `reduced-motion` class.** `widgets/image_bar.py:60-84`.
- **[LOW] STR-15 — `_owner_line_for_visual_y` silent rebuild masks drift.** `widgets/prose.py:600-601`.
- **[LOW] STR-16 — CharacterPacer warns twice with different messages** when no app provided. `character_pacer.py:60, 104`.
- **[LOW] STR-17 — Shortcode vs Unicode emoji dedup paths use separate normalisers** — same intent, different result. `response_flow.py:173, 249`.
- **[LOW] STR-18 — Reserve-clear timer survives rapid cancel; 1-row gap.** `widgets/output_panel.py:421-423`.

---

## Findings — Skin / Theme / Animation / Banner / Status (pass D)

### HIGH

- **[HIGH] SKN-1 — Two parallel skin trees; root `skins/` shadows bundled `hermes_cli/skins/`.** Repo run gets 4 themes instead of 11; `tokyo-night/DESIGN.md` differs between the two trees. → drop root tree or CI-gate it against bundled.

- **[HIGH] SKN-2 — Most skin DESIGN.md files omit `thinking-chroma-{a,b}`, `rule-streaming-color`, `rule-settled-color`, `sub-agent-border`, `user-accent`.** TCSS defaults bleed through theme swap — thinking pulses purple/cyan in Matrix, Solarized, Tokyo-Night. → backfill all 11 skins; lint TCSS `$var` against skin coverage.

- **[HIGH] SKN-3 — `banner_hero` defined in only 1 of 15 skins; tier story invisible.** Every non-Matrix skin renders the bundled hero. → either backfill or drop the per-skin tier story.

- **[HIGH] SKN-4 — TTE widget's `Static` lacks `auto_links=False`** — mid-session TTE plays trigger Gen-2 GC pulses the same way StartupBannerWidget did before its fix. `widgets/tte_widget.py:36`. → propagate the fix.

### MED

- **[MED] SKN-5 — `running-indicator-hi-color` mapped to `warning` in 3 of 4 skins.** Running dot is amber/yellow — same as warn. User can't distinguish "thinking happily" from "warning". → map to `accent` or distinct hue.
- **[MED] SKN-6 — Dim status text is sub-WCAG-AA on dark skins.** `hermes.tcss:78,103-104` + `status_bar.py`. Rich `dim` + explicit dim hex = double dim. → cap effective contrast ≥4.0:1.
- **[MED] SKN-7 — Tooltip uses Textual built-in `$surface`/`$text-muted` with no skin override.** `tooltip.py:23-29`. Illegible on Matrix/Catppuccin. → expose `tooltip-bg/fg` tokens.
- **[MED] SKN-8 — FPS HUD has bg token but no fg token.** `widgets/fps_counter.py:49-52`. Dim text on dim bg. → add `fps-hud-fg/fg-dim`.
- **[MED] SKN-9 — Drawbraille overlay defaults to `trigger=agent_running` + `dim_background=True`.** Fires every turn, dims output behind. `drawbraille_overlay.py:82,90`. → default to `trigger=none`, `dim_background=False`.
- **[MED] SKN-10 — YOLO stripe hard-codes black FG.** `widgets/status_bar.py:927-929`. Breaks future light skins. → token `yolo-fg` or auto-contrast.
- **[MED] SKN-11 — Per-skin `tool-tier-mcp-accent` left at default purple in non-purple skins.** Matrix gets purple gutters on a green theme. → re-tint per skin.
- **[MED] SKN-12 — Tooltip `height: 1` truncates multi-line attachments.** `tooltip.py:28` + `widgets/status_bar.py:1262`. → `height: auto; max-width: 60%`.

### LOW

- **[LOW] SKN-13 — Spinner `style: dots/bounce/pulse` field in DESIGN.md is unread.** `app.py:494`. All skins render Braille dots. → read `skin.get_spinner_style()`.
- **[LOW] SKN-14 — PulseMixin refreshes off-screen widgets at 15Hz.** `animation.py:419-425`. → gate on visibility.
- **[LOW] SKN-15 — `running-indicator-dim` and `spinner-shimmer-dim` differ by 3 hex steps with no semantic reason.** `hermes.tcss:107-108`. → collapse.
- **[LOW] SKN-16 — `lerp_color` linear (not oklab/gamma) — banding visible on thinking gradient.** `animation.py:181-201`.

---

## Findings — Cross-cutting Design System (pass E)

### HIGH

- **[HIGH] DS-1 — Two competing glyph registries plus 86+ literal usages bypass both.** `constants.py:25-49` vs `body_renderers/_grammar.py:23-36`. Skin/accessibility swaps can't reach literals. → unify under `constants.py`; AST gate `il-glyph-1` forbids literal use.

- **[HIGH] DS-2 — Error glyph aliased between `✕` (U+2715) and `✗` (U+2717).** `_grammar.py:35` vs `tool_result_parse.py:311,435,450,520,652,754,824,839,857,919`. Two distinct error marks for the same semantic. → pick `✗`.

- **[HIGH] DS-3 — `▸` carries four unrelated meanings.** Expand toggle (`constants.py:35`), gutter prefix (`streaming_microcopy.py:83,237`), turn-start marker (`browse_types.py:30,40`), chevron (`message_panel.py:122`), summary toggle (`diff.py:322`), path bullet (`search.py:4`). → restrict to "click-to-expand"; document table in concept.md.

- **[HIGH] DS-4 — `tool-tier-*-accent` advertises 7-way distinction; renders as 2 colours.** `hermes.tcss:55-63`. All non-shell tiers collapse to `#0178D4`. → commit to 7 hues or collapse to actual 4 user-facing tiers and delete dead tokens.

### MED

- **[MED] DS-5 — `$user-accent` defaults to `#888888`.** User's own rail is the lowest-contrast actor. Brand reads "Hermes shouts; you whisper." → set warm default (e.g. `#D4A017`).
- **[MED] DS-6 — No global motion arbiter.** Spinner + shimmer + TTE + crossfade + blink cursor + drawbraille all on independent clocks. → extend `AnimOrchestrator` to a `MotionService.should_animate(channel)`; cap N concurrent.
- **[MED] DS-7 — Flash-hint voice drifts.** `Command interrupted` / `press o to open file` / `Color → {color}` / `clipboard empty` / `Compact ON  (/density to toggle)`. Some prefix `⚠ `, some don't. → three voices (state/result/error); centralise prefix in `flash_hint(level=WARN)`.
- **[MED] DS-8 — Truncation verb drifts.** "capped" / "truncated" / "cap hit" / "dropped" — same condition, four phrasings. → `format_truncation(kept, total, unit)`.
- **[MED] DS-9 — Relative-time format drifts.** Session list `3m ago`; tool footer `completed 3m ago`; floor `just now` vs `0s ago`. → shared `format_relative_time(seconds, verb)`.
- **[MED] DS-10 — `ICON_IMAGE = "📎"` (paperclip).** Footer paints `🖼` directly. Constant lies about its glyph. → rename `ICON_ATTACHMENT`; add real `ICON_IMAGE`.

### LOW

- **[LOW] DS-11 — Three phrasings for "terminal too small."** `min_size_overlay.py:39`, `tools_overlay.py:421, 127`. → single helper.
- **[LOW] DS-12 — Feature-named global tokens (`$plan-now-fg`, `$plan-pending-fg`).** `hermes.tcss:28-29`. → move to per-widget DEFAULT_CSS or prefix.

---

## Spec index

Findings cluster into 8 drafted specs. Address them in this order — DSR/VOC/TOK first because their guides anchor every other spec; CMP/TBV/STR are body work that consults the new guides; SKN closes the skin parity gaps; MOT lands last because it relies on a stable visual language.

| Spec | Title | Covers |
|---|---|---|
| `spec_dsr_design_system_registry.md` | Design system registry — glyph + grammar unification | DS-1, DS-2, DS-3, DS-10, TB-1, TB-2 |
| `spec_voc_microcopy_voice.md` | Microcopy voice + shared format helpers | DS-7, DS-8, DS-9, DS-11, CMP-6, TB-9, TBV redundancy |
| `spec_tok_token_taxonomy.md` | Token taxonomy + skin parity contract | DS-4, DS-5, DS-12, SKN-2, SKN-5, SKN-6, SKN-7, SKN-8, SKN-10, SKN-11 |
| `spec_cmp_composer_polish.md` | Composer + overlay UX polish | CMP-1..17 |
| `spec_tbv_tool_block_visual.md` | Tool block visual + body-renderer cleanup | TB-3..16 |
| `spec_str_stream_ux.md` | Streaming / thinking / nameplate / output-pane UX | STR-1..18 |
| `spec_skn_skin_completeness.md` | Skin parity, banner tiers, drawbraille defaults | SKN-1, SKN-3, SKN-4, SKN-9, SKN-12..16 |
| `spec_mot_motion_arbiter.md` | Global motion arbiter + per-channel budget | DS-6, SKN-14, STR-14, related shimmer/pulse |

Each spec is `DRAFT` and uses bug-fix-class edits against `concept.md` v3.6 + the open drift entries of `composer-concept.md`. No new contract surface required.
