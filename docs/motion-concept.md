# Motion Concept: One Policy Gate, One Clock, Five Layers

**Status:** DRAFT
**Version:** 0.3
**Last updated:** 2026-10-16
**Scope:** every time-varying visual in the Textual TUI — the TerminalTextEffects (TTE) startup banner, the braille overlay engines, chrome pulses and shimmers (status bar, nameplate, thinking widget, spinner), stream-time text effects and typewriter pacing, and the tool-block motion channel.
**Audience:** anyone touching `hermes_cli/tui/animation.py`, `anim_engines/`, `anim_orchestrator.py`, `drawbraille_overlay.py`, `drawbraille_renderer.py`, `braille_canvas.py`, `character_pacer.py`, `managed_timer_mixin.py`, `tte_runner.py`, `services/motion.py`, `services/spinner.py`, `widgets/_stream_effect.py`, `widgets/nameplate.py`, `widgets/thinking.py`, `widgets/status_bar.py`, `widgets/startup_banner.py`, `widgets/tte_widget.py`, or a skin's motion keys.

---

## Why this document exists

Motion in the TUI grew through roughly one hundred specs and audits in `~/.hermes/` (skin-animation II–V, drawille v2, crossfade, timer lifecycle, reduced-motion, TTE per-skin startup, nameplate idle, thinking chroma). Each solved one problem. The rules they established live only in the code and in those files. No concept doc names the frame, so a reviewer of a new animation spec has to reconstruct the policy from `services/motion.py`, `docs/concept.md` §"Motion channel", and the skin skill.

This document declares the frame. It does not propose a rewrite. It names the layers, the one policy gate every layer must pass, the one clock every layer should subscribe to, and the vocabulary of triggers. The tool-block motion channel keeps its owner (`docs/concept.md`); this document cites it rather than restating it.

### Design voice

Motion is a signal, not decoration. The user must be able to answer three questions from motion alone: *is the harness alive, what phase is it in, did something just change?* Everything else is ambience and is the first thing suppressed. Idle, the UI is still. Running, exactly one essential signal moves (the spinner or the status pulse) and the rest earn their place within a budget. The aesthetic target is "instrument panel" not "screensaver": motion appears where attention belongs and never competes with text the user is reading.

---

## The frame at a glance

```
   trigger                 policy gate                 clock                     layer
   ───────                 ───────────                 ─────                     ─────
 phase signal ──┐
 idle timer   ──┤     ┌──────────────────────┐   ┌──────────────────┐   ┌─ BANNER   tte_runner / tte_widget
 user action  ──┼───▶ │ MotionService        │──▶│ AnimationClock   │──▶├─ OVERLAY  drawbraille_overlay + anim_engines
 one-shot     ──┘     │ .should_animate(     │   │ FRAME_POLICY.hz  │   ├─ CHROME   status_bar / nameplate / thinking / spinner
                      │   Channel, Tier)     │   │ = 30             │   ├─ STREAM   character_pacer / _stream_effect
                      │ reduced-motion ×     │   │ (15 Hz tick API  │   └─ BLOCK    tool_blocks motion channel
                      │ budget × visibility  │   │  kept for tests) │        (owner: docs/concept.md)
                      └──────────────────────┘   └──────────────────┘
                                 ▲
                      skins re-tint and pick
                      effects; never decide
                      *when* motion fires
```

Three axes (LAYER × TIER × TRIGGER), one policy gate (`MotionService.should_animate`), one frame owner (`AnimationClock` under `FRAME_POLICY`), one timer lifecycle (`ManagedTimerMixin`).

---

## The axes

| Axis | Values | Question | Resolver |
|------|--------|----------|----------|
| **LAYER** | `BANNER, OVERLAY, CHROME, STREAM, BLOCK` | Where on screen does the motion live, and which module owns it? | Static: the owner table below. A module belongs to exactly one layer. |
| **TIER** | `ESSENTIAL (0), EXPRESSIVE (1), AMBIENT (2)` | How much does the user lose if this motion is suppressed? | Declared by the caller at `should_animate(ch, tier)`; `services/motion.py:26`. |
| **TRIGGER** | phase signal (`thinking, reasoning, tool, token, waiting, error, complete`), idle timer, user action, one-shot | What started the motion, and what stops it? | Phase signals: `DrawbrailleOverlay.signal(event)` call sites in `app.py`, `services/tools.py`, `services/watchers.py`. Idle: `AssistantNameplate` idle beat (`nameplate.py:94-95`). User: `/anim`, `AnimConfigPanel`. One-shot: TTE banner, nameplate glitch spike. |

TIER is the only axis the policy gate reads. LAYER decides the owner and the config surface. TRIGGER decides lifetime and is the vocabulary a new effect must map onto before it is specified.

### TIER values and what they mean

| Tier | Members today | Reduced-motion | Budget |
|---|---|---|---|
| `ESSENTIAL` | `Channel.SPINNER` during a run | always allowed | not counted |
| `EXPRESSIVE` | `Channel.SHIMMER`, `Channel.CURSOR`, `Channel.PULSE` | suppressed | counted against `_budget = 3` |
| `AMBIENT` | `Channel.TTE`, `Channel.CROSSFADE`, `Channel.DRAWBRAILLE` | suppressed | counted; first to lose under pressure |

`Channel` is the closed enum at `services/motion.py:16`. Adding a channel is a vocabulary change under this document, not a local edit.

---

## Layer owners

| LAYER | Modules | Config keys (`hermes_cli/config.py`) | Skin surface | Tests |
|---|---|---|---|---|
| **BANNER** | `tte_runner.py` (`iter_frames`, `run_effect`, `resolve_effect`), `widgets/tte_widget.py`, `widgets/startup_banner.py`, `_tte_cache.py`, `_banner_geo_cache.py`, `_banner_data_cache.py` | `startup_text_effect` (line 1129: `enabled`, `effect`, `max_wall_s`, `max_frames`, `fps`, `params`), `startup_logo_text_effect` (line 1137), `startup_sdf_splash` (line 1223) | per-skin TTE effect and gradient stops (`docs/reference_hermes_skin_skill.md`) | `test_tte_runner.py`, `test_per_skin_startup_tte.py`, `test_startup_tte_pipeline.py`, `test_tte_cache.py`, `test_tte_banner_race.py`, `test_logo_tte.py` |
| **OVERLAY** | `drawbraille_overlay.py` (`DrawbrailleOverlay`, `DrawbrailleOverlayCfg`, `DrawbrailleScrim`), `drawbraille_renderer.py`, `braille_canvas.py`, `anim_orchestrator.py` (`AnimOrchestrator`: engine pick, carousel, phase signal, SDF), `anim_engines/` (33 engines in `_helix`, `_flow`, `_geometric`, `_organic`, `_math`, `_special`; `CompositeEngine`, `CrossfadeEngine`; `registry.py` is the catalogue) | `drawbraille_overlay` (line 1193: `enabled`, `animation`, `trigger`, `fps` = 20, `position`, `size`, fade frames, `hue_shift_speed`, `sdf_*`) | colour, `color_secondary`, `multi_color`; engine choice | `test_anim_engines_new.py`, `test_anim_orchestrator.py`, `test_anim_overlay.py`, `test_drawbraille_*.py`, `test_anim_engine_registry.py`, `test_anim_crossfade_and_sdf_timeout.py` |
| **CHROME** | `widgets/status_bar.py` (PulseMixin pulse, streaming shimmer), `widgets/nameplate.py` (`_NPState` idle/active morph, idle beat, glitch), `widgets/thinking.py` (braille `_AnimSurface`, chroma gradient), `services/spinner.py` (`SpinnerService` frames, helix spinner, hint phase) | `spinner_style` (line 1089), `running_indicator_pulse` (read by `widgets/utils.py:_pulse_enabled`), `nameplate_effects`, `nameplate_idle_effect`, `nameplate_morph_speed`, `nameplate_glitch` (line 1232-1235) | colours; `docs/spec_thinking_chroma_gradient.md` for the thinking surface | `test_nameplate*.py`, `test_thinking_widget_*.py`, `test_thinking_chroma_gradient.py`, `test_header_spinner_removal.py`, `test_polish_animation.py` |
| **STREAM** | `character_pacer.py` (`CharacterPacer`: cps pacing on the shared clock, frame-aware catch-up), `stream_effects.py` (`_EFFECT_MAP` effect registry, effect parameter schema and `normalize_stream_effect_config`, `STREAM_EFFECT_POLICY`, `StreamEffectRenderer` time contract), `ansi.py` (`StreamPresentationInput`: incremental cluster and ANSI input assembly), `widgets/_stream_effect.py` (`_stream_effect_cfg`), effect application in `widgets/renderers.py` (LiveLine, thinking labels), archive presentation in the transcript window controller | `typewriter` (line 704: `enabled`, `speed` = 60 cps, `burst_threshold`, `cursor`), `stream_effect` (line 685: `enabled` is an `_EFFECT_MAP` key; parameters, defaults, and bounds per the schema in `stream_effects.py`, owner `specs/2026-10-16-stream-effects-config-spec.md` SEC-1) | `x-hermes.stream_effect` or `stream_effect` in the skin file overrides config | `test_character_pacer.py`, `test_timer_pacer_lifecycle.py`, `test_stream_effects.py`, `test_stream_effect_config.py`, `test_se_stream_effects_wire.py` |
| **BLOCK** | `tool_blocks/_streaming.py`, `services/feedback.py` | none beyond the skin | re-tint only | `test_invariants.py` and the tool-block list in `.claude/CLAUDE.md` |

**STREAM archive presentation group.** The transcript window controller owns one optional motion group for its live tail: pacing, cursor blink, and effect decoration share one `Channel.CURSOR` / `Tier.EXPRESSIVE` registration under M-2. Only that controller registers or releases it; other CURSOR callers only query policy. Presentation reads text that `TranscriptService` has already admitted, behind a presentation watermark, and gates paint on the mounted view revision. Required capture, archive writes, and projection stay outside the group. Policy denial promotes text without motion. Owner: `specs/2026-10-16-stream-effects-archive-spec.md` SEA-1.

**BLOCK is owned by `docs/concept.md`** ("Motion channel", `MOTION_FREEZE_THRESHOLD_S = 1.5`, 600 ms settled state, skeleton pulse, SK-1 reduced-motion skip). This document does not restate those clauses. A change to BLOCK motion is a `docs/concept.md` change.

**Shared infrastructure (no layer):** `animation.py` (`AnimationClock`, `FramePolicy`, `FRAME_POLICY`, `FrameRefreshMixin`, `lerp`, `lerp_color`, `lerp_color_oklab`, `pulse_phase`, easing), `managed_timer_mixin.py` (`ManagedTimerMixin._register_timer`, unmount cancel), `services/motion.py` (`MotionService`), `perf.py` (`FrameRateProbe`, `StreamJitterProbe`, `record_frame_metric`), `widgets/fps_counter.py`, `frame_screen.py` (deferred frame cost measurement; untracked at the time of writing).

---

## Invariants

**M-1 — Single reduced-motion chokepoint.**
All reduced-motion state flows through `MotionService.set_reduced_motion` (SKN2-13, `services/motion.py:80`). Two sources feed it: the env var `HERMES_REDUCED_MOTION` and the config key `tui.reduced_motion` (`app.py:1065-1073`). The chokepoint toggles the app CSS class and posts `ReducedMotionChanged`. A widget reacts through `on_reduced_motion_changed` (example: `drawbraille_overlay.py:623`). No module reads the env var or the config key for itself. Gate: `test_reduced_motion_gate.py`.

**M-2 — One policy gate before any animation starts.**
Caller protocol (`services/motion.py:45`): call `should_animate(ch, tier)`, then `register(ch)`, then `unregister(ch)` in `finally`. `ESSENTIAL` always passes. `EXPRESSIVE` and `AMBIENT` fail under reduced motion and fail when `len(_active) >= _budget` (3). `should_animate_widget` additionally returns `False` when the widget's region area is 0. Gate: `test_motion_arbiter.py`.

**M-3 — One frame owner.**
Periodic redraw subscribes to `AnimationClock` under `FRAME_POLICY` (`hz = 30`; `animation.py:343`). A widget that still uses `set_interval` must register the handle through `ManagedTimerMixin._register_timer` so unmount cancels it, or carry an `il-timer-exempt` token with a reason (example: `status_bar.py:508`, `:804`). Gates: `test_anim_timer_lifecycle.py`, `test_timer_pacer_lifecycle.py`, `test_frame_scheduler.py`, the `il-timer` gate in `test_invariants.py`.

**M-4 — Closed trigger vocabulary.**
Phase signals are the seven strings `thinking, reasoning, tool, token, waiting, error, complete`. `AnimOrchestrator.on_phase_signal` maps them to engine categories through the table at `anim_engines/registry.py:123-128` (`complete` maps to no switch so the fade-out is not interrupted). A new phase is a vocabulary change under this document and under `docs/concept.md` PHASE if it also names a tool-block state.

**M-5 — Skins re-tint and select; they never decide when.**
A skin may set colours, gradient stops, the TTE effect name, the overlay engine, and `stream_effect` parameters. A skin cannot add a trigger, change a tier, or bypass M-1 or M-2. This is the same boundary `docs/concept.md` §"Channels" draws for the BLOCK layer. Colour tokens must be edited in both `hermes.tcss` and `DESIGN.md` component vars, and must be bare hex (`feedback_skin_design_md_overrides_tcss`, `reference_single_level_css_var`).

**M-6 — Motion never blocks text.**
STREAM effects act on at most the trailing `length` characters (default 16) or a bounded frame or step window from the SEC-1 schema, so committed text is readable while the effect runs. `CharacterPacer` clamps overdue time to a catch-up horizon: the larger of two shared frame periods and two character intervals. One callback reveals at most `1 + floor(cps * horizon)` units, so a stall never bursts the backlog; excess time credit is discarded, buffered text never is. Owner: `specs/2026-10-16-stream-effects-pacing-spec.md` SEP-1. Exactly-once paragraph delivery (`docs/streaming-concept.md` I-2) is unaffected by any STREAM effect; effects style strips, they do not emit paragraphs.

**M-7 — One colour interpolator.**
`lerp_color` / `lerp_color_oklab` in `animation.py` are the only colour interpolators. `t = (phase + i/n) % 1.0` never reaches the pure endpoint; tests diff outputs instead of asserting the literal (`feedback_lerp_color_exact_endpoint`). Textual has no CSS transitions, so any crossfade is a timer over these functions (`feedback_wave2_gotchas`).

**M-8 — STREAM effects advance on elapsed time and report frame demand.**
Effect progress is a function of monotonic elapsed time, not of tick count. `StreamEffectRenderer.advance_tui(now)` returns visible change; `needs_frame_tui()` returns pending future work, including staggered arrivals. A tick with no visible change does not end the subscription. A late frame computes the current stage directly and never replays ticks. `render_tui` reads no clock, draws no random value, and mutates no state. Owners release the subscription when finite work settles, when a continuous owner retires, or on policy denial. Owner: `specs/2026-10-16-stream-effects-rendering-spec.md` SER-3.

---

## Failure modes

| ID | Symptom | Mechanism | Invariant | Status |
|---|---|---|---|---|
| FM-M-1 | Timer keeps firing after widget unmount; CPU stays high at idle | `set_interval` handle not registered with `ManagedTimerMixin` | M-3 | Closed by `2026-05-01-anim-timer-lifecycle-spec.md`; gate in `test_anim_timer_lifecycle.py` |
| FM-M-2 | Shimmer or overlay still moves under reduced motion | module read `HERMES_REDUCED_MOTION` itself, or skipped `should_animate` | M-1, M-2 | Closed for ThinkingWidget and overlay (`2026-04-24-tui-design-04-motion-reduced-motion-spec.md`, still marked DRAFT; code landed per `test_reduced_motion_gate.py`). Doc status needs reconciliation. |
| FM-M-3 | Startup banner shows stale geometry or colours after a skin or TTE change | `~/.cache/hermes/{tte,banner_geo,banner_data}` not cleared | BANNER owner | Open by design; procedure in `feedback_delete_startup_cache` |
| FM-M-4 | 24-bit foreground loses its blue channel in the banner | ANSI background stripper consumed `38;2;…` as a `4x` background code | BANNER owner | Closed (`project_strip_ansi_bg_fg_corruption_fix`) |
| FM-M-5 | Circular import when a STREAM or CHROME module imports `body_renderers` | `StallLevel` / `streaming_microcopy` chain | layer boundary | Closed: `StallLevel` lives in `stall_level.py`; lazy imports (`feedback_stall_level_circular_import`, `feedback_streaming_microcopy_circular_import`) |
| FM-M-6 | Two liveness signals compete during streaming (status pulse and token shimmer) | both EXPRESSIVE, both allowed by budget | design, not gate | Handled locally: `status_bar.py:778` stops the pulse while tokens flow (S0-D). No gate; see drift D-2. |

---

## Drift (observed 2026-10-10)

- **D-1.** `_stream_effect_cfg` (`widgets/_stream_effect.py`) and `_pulse_enabled` (`widgets/utils.py:301`) read `config.yaml` directly. They bypass `MotionService`, so a STREAM effect or the status pulse can be enabled by config while M-2 would have denied it. Low risk today because both are also gated downstream, but there is no single answer to "what is animating now".
- **D-2.** Mutual exclusion between concurrent EXPRESSIVE channels (FM-M-6) is enforced at the call site, not by the gate. The budget counts channels; it does not rank them.
- **D-3.** Config keys for one layer are split across sections: `typewriter` and `stream_effect` sit under `terminal` (line 695-709), reduced motion under `tui`, the overlay and nameplate keys under the display section (line 1193-1235). The split is historical.
- **D-4.** `2026-04-24-tui-design-04-motion-reduced-motion-spec.md` is `DRAFT` while its tests exist. Either the header or the test file is wrong; the header is the likelier error.
- **D-5.** `frame_screen.py`, `test_frame_scheduler.py`, and `test_frame_pipeline_load.py` are untracked. If they land, `FramePolicy` gains a second measurement surface and this document's M-3 should name it.

---

## How to specify a new motion

1. Name the LAYER. If it is BLOCK, stop and write against `docs/concept.md`.
2. Name the TRIGGER from the closed vocabulary. If none fits, the spec is a vocabulary change and needs approval.
3. Declare the TIER. Anything the user can lose without losing liveness or phase is `AMBIENT`.
4. Name the `Channel`. Reuse one; a new channel is a vocabulary change.
5. Show the `should_animate` → `register` → `unregister` sequence and the clock subscription or `_register_timer` call.
6. State what the skin may set (colours, parameters) and what it may not (trigger, tier).
7. State the reduced-motion behaviour explicitly, even when it is "off".
8. Name the targeted test files from the owner table that the change must keep green, plus `test_invariants.py`.

Ideas that have not been specified yet are collected in `/home/xush/.hermes/tui-visual-concepts-brainstorm.md` and `/home/xush/.hermes/tui-animation-novel-techniques.md`. Neither is a spec.

---

## Relationship to other concept docs

- `docs/concept.md` owns BLOCK motion (motion channel, stall freeze, settled state). This document cites it and adds nothing to it.
- `docs/streaming-concept.md` owns paragraph delivery. STREAM effects here are pure styling over its write surface (M-6).
- `docs/composer-concept.md` owns the chevron and flash signals of the input row. Those are feedback flashes through `services/feedback.py`, not timed animation, and stay outside this document.
- `docs/spec_thinking_chroma_gradient.md` is the detailed spec for one CHROME surface.
- `docs/project_skin_palette_spec.md` and `docs/reference_hermes_skin_skill.md` own the colour tokens and TTE effect list a skin may set (M-5).

---

## Changelog

- **0.3 (2026-10-16)** — user-approved group B amendment (SEC-1): the STREAM row names `_EFFECT_MAP` and the effect parameter schema in `stream_effects.py` as owners of effect names and parameters, and stops copying the name list. M-6 no longer lists `flash`, which reads no parameter. Status stays DRAFT.
- **0.2 (2026-10-16)** — user-approved group A amendments from the streaming text-effects series: M-6 frame-aware catch-up (SEP-1), STREAM owner table and archive presentation group (SEA-1, SER-2), new M-8 elapsed-time/frame-demand contract (SER-3). The SEC-1 parameter owner stays unrecorded until group B approval. Status stays DRAFT.
- **0.1 (2026-10-10)** — initial DRAFT. Frame declared from the code as of commit `2354ca202`: LAYER × TIER × TRIGGER, invariants M-1 to M-7, failure modes FM-M-1 to FM-M-6, drift D-1 to D-5. No code change proposed.
