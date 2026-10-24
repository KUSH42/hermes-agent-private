# Motion Concept: One Policy Gate, One Clock, Five Layers

**Status:** DRAFT (REVIEWED)
**Version:** 0.7
**Last updated:** 2026-10-24
**Scope:** every time-varying visual in the Textual TUI — the TerminalTextEffects (TTE) startup banner, the braille overlay engines, chrome pulses and shimmers (status bar, nameplate, thinking widget, spinner), stream-time text effects and typewriter pacing, and the tool-block motion channel.
**Audience:** anyone touching `hermes_cli/tui/animation.py`, `anim_engines/`, `anim_orchestrator.py`, `drawbraille_overlay.py`, `drawbraille_renderer.py`, `braille_canvas.py`, `character_pacer.py`, `stream_presentation.py` (planned), `managed_timer_mixin.py`, `tte_runner.py`, `services/motion.py`, `services/spinner.py`, `widgets/_stream_effect.py`, `widgets/nameplate.py`, `widgets/thinking.py`, `widgets/status_bar.py`, `widgets/startup_banner.py`, `widgets/tte_widget.py`, or a skin's motion keys.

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

| Tier | Callers today (channel) | Reduced-motion | Budget |
|---|---|---|---|
| `ESSENTIAL` | none; `Channel.SPINNER` has no caller, and the spinner shimmer calls `SHIMMER` / `EXPRESSIVE` (`services/spinner.py:120-121`) | always allowed | always passes; a registered channel still counts in `_active` |
| `EXPRESSIVE` | `SHIMMER`, `PULSE`, `CURSOR` (`execute_code_block.py:237`, `widgets/renderers.py:601`) | denied | denied when `len(_active) >= _budget` |
| `AMBIENT` | `TTE` (`widgets/thinking.py:621`), `DRAWBRAILLE`, `CURSOR` (`write_file_block.py:99`, `execute_code_block.py:158`); `CROSSFADE` has no caller | denied | same rule as `EXPRESSIVE`; the gate does not rank tiers (D-2) |

`Channel` is the closed enum at `services/motion.py:16`. A channel has no fixed tier; each call declares one. `_budget` defaults to 3, and `/anim budget` sets 1 to 10 at run time (`services/motion.py:117`, `services/commands.py:1587`). Adding a channel is a vocabulary change under this document, not a local edit.

---

## Layer owners

| LAYER | Modules | Config keys (`hermes_cli/config.py`) | Skin surface | Tests |
|---|---|---|---|---|
| **BANNER** | `tte_runner.py` (`iter_frames`, `run_effect`, `resolve_effect`), `widgets/tte_widget.py`, `widgets/startup_banner.py`, `services/io.py` (`play_effects_async`), `app_utils.py` (`_run_effect_sync`), `overlays/effects.py` (effect preview), `_tte_cache.py`, `_banner_geo_cache.py`, `_banner_data_cache.py`; the startup playback decision in the repository-root `cli.py` (`_get_startup_text_effect_config`, `_get_startup_logo_tte_config`, `_play_startup_text_effect`) | `display.startup_text_effect` (`enabled`, `effect`, `max_wall_s`, `max_frames`, `fps`, `params`), `display.startup_logo_text_effect`, `display.startup_sdf_splash` | per-skin TTE effect and gradient stops (`docs/reference_hermes_skin_skill.md`) | `test_tte_runner.py`, `test_per_skin_startup_tte.py`, `test_startup_tte_pipeline.py`, `test_tte_cache.py`, `test_tte_banner_race.py`, `test_logo_tte.py` |
| **OVERLAY** | `drawbraille_overlay.py` (`DrawbrailleOverlay`, `DrawbrailleOverlayCfg`, `DrawbrailleScrim`), `drawbraille_renderer.py`, `braille_canvas.py`, `anim_orchestrator.py` (`AnimOrchestrator`: engine pick, carousel, phase signal, SDF), `anim_engines/` (33 engines in `_helix`, `_flow`, `_geometric`, `_organic`, `_math`, `_special`; `CompositeEngine`, `CrossfadeEngine`; `registry.py` is the catalogue) | `display.drawbraille_overlay` (`enabled`, `animation`, `trigger`, `fps` = 20, `position`, `size`, fade frames, `hue_shift_speed`, `sdf_*`) | colour, `color_secondary`, `multi_color`; engine choice | `test_anim_engines_new.py`, `test_anim_orchestrator.py`, `test_anim_overlay.py`, `test_drawbraille_*.py`, `test_anim_engine_registry.py`, `test_anim_crossfade_and_sdf_timeout.py` |
| **CHROME** | `widgets/status_bar.py` (PulseMixin pulse, streaming shimmer), `widgets/nameplate.py` (`_NPState` idle/active morph, idle beat, glitch), `widgets/thinking.py` (braille `_AnimSurface`, chroma gradient), `services/spinner.py` (`SpinnerService` frames, helix spinner, hint phase) | `display.spinner_style`, `display.nameplate_effects`, `display.nameplate_idle_effect`, `display.nameplate_morph_speed`, `display.nameplate_glitch`; `display.running_indicator_pulse` is not in `DEFAULT_CONFIG` and is read only by `widgets/utils.py:_pulse_enabled` | colours; `docs/spec_thinking_chroma_gradient.md` for the thinking surface | `test_nameplate*.py`, `test_thinking_widget_*.py`, `test_thinking_chroma_gradient.py`, `test_header_spinner_removal.py`, `test_polish_animation.py` |
| **STREAM** | `stream_presentation.py` (`StreamPresentation`: shared reveal/effect/cursor coordination; approved design, not implemented), `character_pacer.py` (`CharacterPacer`: cps pacing on the shared clock, frame-aware catch-up), `stream_effects.py` (`_EFFECT_MAP` effect registry, effect parameter schema and `normalize_stream_effect_config`, `STREAM_EFFECT_POLICY`, `StreamEffectRenderer` time contract), `ansi.py` (`StreamPresentationInput`: incremental cluster and ANSI input assembly), `widgets/_stream_effect.py` (`_stream_effect_cfg`), effect application in `widgets/renderers.py` (LiveLine, thinking labels), archive presentation in the transcript window controller | `typewriter` (line 704: `enabled`, `speed` = 60 cps, `burst_threshold`, `cursor`), `stream_effect` (line 685: `enabled` is an `_EFFECT_MAP` key; parameters, defaults, and bounds per the schema in `stream_effects.py`, owner `specs/2026-10-16-stream-effects-config-spec.md` SEC-1) | `x-hermes.stream_effect` or `stream_effect` in the skin file overrides config | `test_stream_presentation.py` (planned), `test_character_pacer.py`, `test_timer_pacer_lifecycle.py`, `test_stream_effects.py`, `test_stream_effect_config.py`, `test_se_stream_effects_wire.py` |
| **BLOCK** | `tool_blocks/_streaming.py`, `services/feedback.py` | none beyond the skin | re-tint only | `test_invariants.py` and the tool-block list in `.claude/CLAUDE.md` |

**STREAM shared presentation coordination (approved design; not implemented).**
The planned `StreamPresentation` coordinator composes pending reveal, effect
sampling, and the presentation cursor for `ArchivePresentation` and the demo.
The [library spec](../specs/2026-10-24-stream-presentation-library-spec.md)
owns its internal API and archive adapter migration. It delegates pacing to
M-6, scheduling to M-3, and effect progress and rendering to M-8. Host adapters
retain policy checks and registration under M-2; the coordinator owns no
policy registration. The archive retains admission, receipts, source
watermarks, resource reservations, view eligibility, and durable capture under
[SEA-1](../specs/2026-10-16-stream-effects-archive-spec.md#sea-1--animate-archive-presentation-without-pacing-capture).
The [demo spec](../specs/2026-10-24-stream-effects-demo-spec.md) owns its
controls, arrival scheduling, completion policy, export, and acceptance.
Its SDE-1 owns a separate demo app policy service and motion group; the demo
does not share the Hermes archive registration.

**STREAM archive presentation group.** The transcript window controller owns one optional motion group for its live tail: pacing, cursor blink, and effect decoration share one `Channel.CURSOR` / `Tier.EXPRESSIVE` registration under M-2. Within the Hermes app's policy service, only that controller registers or releases it; other CURSOR callers only query policy. Presentation reads text that `TranscriptService` has already admitted, behind a presentation watermark, and gates paint on the mounted view revision. Required capture, archive writes, and projection stay outside the group. Policy denial promotes text without motion. Owner: `specs/2026-10-16-stream-effects-archive-spec.md` SEA-1.

**BLOCK is owned by `docs/concept.md`** ("Motion channel", `MOTION_FREEZE_THRESHOLD_S = 1.5`, 600 ms settled state, skeleton pulse, SK-1 reduced-motion skip). This document does not restate those clauses. A change to BLOCK motion is a `docs/concept.md` change.

**Shared infrastructure (no layer):** `animation.py` (`AnimationClock`, `FramePolicy`, `FRAME_POLICY`, `FrameRefreshMixin`, `widget_clock`, `frame_refresh`, `frame_interval`, `PulseMixin`, `shimmer_text`, `lerp`, `lerp_color`, `lerp_color_rgb`, `lerp_color_oklab`, `pulse_phase`, easing), `managed_timer_mixin.py` (`ManagedTimerMixin._register_timer`, unmount cancel), `HermesApp._track_timer` (`app.py:1446`), `services/motion.py` (`MotionService`), `perf.py` (`FrameRateProbe`, `StreamJitterProbe`, `record_frame_metric`), `widgets/fps_counter.py`, `frame_screen.py` (deferred frame cost measurement).

---

## Invariants

**M-1 — Single reduced-motion chokepoint.**
All reduced-motion state flows through `MotionService.set_reduced_motion` (SKN2-13, `services/motion.py:80`). Three sources feed it: the env var `HERMES_REDUCED_MOTION` read with `is_truthy_env` and the config key `tui.reduced_motion`, which is not in `DEFAULT_CONFIG` (both `app.py:1064-1073`), and the `/anim motion` command (`services/commands.py:1604`). The chokepoint toggles the app CSS class and posts `ReducedMotionChanged`. A widget reacts through `on_reduced_motion_changed` (example: `drawbraille_overlay.py:638`). No module reads the env var or the config key for itself. Known exceptions: BANNER startup playback (D-6) and the CHROME status bar (D-8). Gate: `test_reduced_motion_gate.py`.

**M-2 — One policy gate before any animation starts.**
Caller protocol (`services/motion.py:45`): call `should_animate(ch, tier)`, then `register(ch)`, then `unregister(ch)` in `finally`. `ESSENTIAL` always passes. `EXPRESSIVE` and `AMBIENT` fail under reduced motion and fail when `len(_active) >= _budget` (default 3; see the TIER table). `should_animate_widget` additionally returns `False` when the widget's region area is 0. `_active` is a set of channels, so registration is per channel, not per caller: when several owners share a channel (for example `SHIMMER`), one owner's `unregister` releases it for all of them (D-2). BANNER playback does not call the gate today (D-6). Several CHROME callers query without registering (D-9); for them M-2 is the target, not current behaviour. Gate: `test_motion_arbiter.py`.

**M-3 — One frame owner.**
Periodic redraw on the event loop subscribes to `AnimationClock` under `FRAME_POLICY` (`hz = 30`; `animation.py:357`), through `AnimationClock.subscribe`, `frame_interval`, or `frame_refresh`. A widget timer from `set_interval` or `set_timer` registers its handle through `ManagedTimerMixin._register_timer` so widget unmount cancels it. App-level and service timers use `HermesApp._track_timer`, which creates a one-shot timer that app unmount cancels. Otherwise the call carries an `il-timer-exempt` token with a reason (example: `status_bar.py:509`, `:805`). Off-loop frame producers are outside this invariant: only the producer threads that iterate `iter_frames` (`widgets/tte_widget.py`, the repository-root `cli.py`) and the executor call in `services/io.py` pace their own frames. The startup playback consumer is on the loop (D-10). This document sets no stop or retirement rule for the producers. `specs/2026-10-16-stream-effects-tte-spec.md` (DRAFT) proposes one for `TTEWidget` in SET-1 and for `IOService.play_effects_async` in SET-2; the `cli.py` startup producers have none. The startup resolver `_get_startup_text_effect_config` in the repository-root `cli.py` owns the one BANNER frame rate: the startup producers generate at it and the startup playback interval (D-10) consumes at it. Gates: `test_anim_timer_lifecycle.py`, `test_timer_pacer_lifecycle.py`, `test_frame_scheduler.py`, `test_iltimer_1_tui_wide` in `test_invariants.py`.

**M-4 — Closed trigger vocabulary.**
Phase signals are the seven strings `thinking, reasoning, tool, token, waiting, error, complete`. `AnimOrchestrator.on_phase_signal` maps them to engine categories through the table at `anim_engines/registry.py:123-128` (`complete` maps to no switch so the fade-out is not interrupted). A new phase is a vocabulary change under this document and under `docs/concept.md` PHASE if it also names a tool-block state.

**M-5 — Skins re-tint and select; they never decide when.**
A skin may set colours, gradient stops, the TTE effect name, the overlay engine, and `stream_effect` parameters. A skin cannot add a trigger, change a tier, or bypass M-1 or M-2. This is the same boundary `docs/concept.md` §"Channels" draws for the BLOCK layer. Colour tokens must be edited in both `hermes.tcss` and the skin's `hermes_cli/skins/<skin>/DESIGN.md` component vars, and must be bare hex (`feedback_skin_design_md_overrides_tcss`, `reference_single_level_css_var`).

**M-6 — Motion never blocks text.**
STREAM effects act on at most the trailing `length` characters (default 16) or a bounded frame or step window from the SEC-1 schema, so committed text is readable while the effect runs. `CharacterPacer` clamps overdue time to a catch-up horizon: the larger of two shared frame periods and two character intervals. One callback reveals at most `1 + floor(cps * horizon)` units, so a stall never bursts the backlog; excess time credit is discarded, buffered text never is. Owner: `specs/2026-10-16-stream-effects-pacing-spec.md` SEP-1. Exactly-once paragraph delivery (`docs/streaming-concept.md` I-2) is unaffected by any STREAM effect; effects style strips, they do not emit paragraphs.

**M-7 — One colour interpolator.**
New motion code interpolates colour only through `lerp_color`, `lerp_color_rgb`, or `lerp_color_oklab` in `animation.py`. Three local interpolators predate this rule (D-7). Moving an existing caller to the shared helpers is a separate change, because rounding differs and output colours can change. A change that restructures an existing caller can keep that caller's local interpolator; new call sites in other modules use the shared helpers. `t = (phase + i/n) % 1.0` never reaches the pure endpoint; tests diff outputs instead of asserting the literal (`feedback_lerp_color_exact_endpoint`). Textual has no CSS transitions, so any crossfade is a timer over these functions (`feedback_wave2_gotchas`).

**M-8 — STREAM effects advance on elapsed time and report frame demand.**
Effect progress is a function of monotonic elapsed time, not of tick count. `StreamEffectRenderer.advance_tui(now)` returns visible change; `needs_frame_tui()` returns pending future work, including staggered arrivals. A tick with no visible change does not end the subscription. A late frame computes the current stage directly and never replays ticks. `render_tui` reads no clock, draws no random value, and mutates no state. Owners release the subscription when finite work settles, when a continuous owner retires, or on policy denial. Owner: `specs/2026-10-16-stream-effects-rendering-spec.md` SER-3.

**M-9 — Layout runs on geometry events; paint runs every frame.**
This rule applies to every layer and to the transcript history window. Layout and paint are separate steps:

1. Layout runs only on a geometry event: a new row, a new widget, or a width change. Geometry events are grouped: one layout per group reveal or committed line, never one per character.
2. A frame paints without layout. It refreshes only the changed regions or rows and never calls `refresh(layout=True)`. An effect recolors only its trailing animated characters (M-6).
3. Frame-path code does not read `Widget.region` or `Widget.size` after a layout; it uses the positions that the last layout recorded.
4. No code holds Textual's app-wide batch longer than one `FRAME_POLICY` period, and no single work unit blocks the event loop longer than the accepted frame gap (owner `specs/2026-10-18-transcript-query-scaling-spec.md` THQ-D6).

Reason: a held batch or a long layout stops every animation paint, including the ESSENTIAL signal, and the planned per-character color reveal in STREAM needs paints without layout. No gate exists yet; current violations are in D-11.

---

## Failure modes

| ID | Symptom | Mechanism | Invariant | Status |
|---|---|---|---|---|
| FM-M-1 | Timer keeps firing after widget unmount; CPU stays high at idle | `set_interval` handle not registered with `ManagedTimerMixin` | M-3 | Closed by `specs/archive/2026-05-01-anim-timer-lifecycle-spec.md`; gate in `test_anim_timer_lifecycle.py` |
| FM-M-2 | Shimmer or overlay still moves under reduced motion | module read `HERMES_REDUCED_MOTION` itself, or skipped `should_animate` | M-1, M-2 | Closed for ThinkingWidget and overlay (`specs/archive/2026-04-24-tui-design-04-motion-reduced-motion-spec.md`, still marked DRAFT; code landed per `test_reduced_motion_gate.py`). Doc status needs reconciliation. |
| FM-M-3 | Startup banner shows stale geometry or colours after a skin or TTE change | `~/.cache/hermes/{tte,banner_geo,banner_data}` not cleared | BANNER owner | Open by design; procedure in `feedback_delete_startup_cache` |
| FM-M-4 | 24-bit foreground loses its blue channel in the banner | ANSI background stripper consumed `38;2;…` as a `4x` background code | BANNER owner | Closed (`project_strip_ansi_bg_fg_corruption_fix`) |
| FM-M-5 | Circular import when a STREAM or CHROME module imports `body_renderers` | `StallLevel` / `streaming_microcopy` chain | layer boundary | Closed: `StallLevel` lives in `stall_level.py`; lazy imports (`feedback_stall_level_circular_import`, `feedback_streaming_microcopy_circular_import`) |
| FM-M-6 | Two liveness signals compete during streaming (status pulse and token shimmer) | the status pulse passes `PULSE` / `EXPRESSIVE`; the streaming label shimmer calls no gate (D-8) | design, not gate | Handled locally: `status_bar.py:778` stops the pulse while tokens flow (S0-D). No gate; see drift D-2. |

---

## Drift (observed 2026-10-10, rechecked 2026-10-16)

- **D-1.** `_stream_effect_cfg` (`widgets/_stream_effect.py`) and `_pulse_enabled` (`widgets/utils.py:301`) read `config.yaml` directly. They bypass `MotionService`, so a STREAM effect or the status pulse can be enabled by config while M-2 would have denied it. Low risk today because both are also gated downstream, but there is no single answer to "what is animating now".
- **D-2.** Mutual exclusion between concurrent EXPRESSIVE channels (FM-M-6) is enforced at the call site, not by the gate. The budget counts channels; it does not rank them, and it counts a shared channel once however many owners register it.
- **D-3.** Config keys for one layer are split across sections: `typewriter` and `stream_effect` sit under `terminal`, reduced motion under `tui` (not in `DEFAULT_CONFIG`), and the banner, overlay, spinner, and nameplate keys under `display`. The split is historical.
- **D-4.** `specs/archive/2026-04-24-tui-design-04-motion-reduced-motion-spec.md` is `DRAFT` while its tests exist. Either the header or the test file is wrong; the header is the likelier error.
- **D-5.** Closed 2026-10-16: `frame_screen.py`, `test_frame_scheduler.py`, and `test_frame_pipeline_load.py` are tracked since `01be906ffd2`; M-3 names the scheduler gate.
- **D-6.** BANNER bypasses M-1 and M-2. The repository-root `cli.py` (`_get_startup_text_effect_config`, `_get_startup_logo_tte_config`) reads `tui.reduced_motion` and `HERMES_REDUCED_MOTION` itself, with `os.environ.get`, so `HERMES_REDUCED_MOTION=0` disables the banner while `is_truthy_env` leaves the TUI animated. `TTEWidget`, `IOService.play_effects_async`, and the effect preview in `overlays/effects.py` call no gate. The preview runs `run_effect` synchronously on the event loop without `App.suspend()` (`overlays/effects.py:192`), and M-3 does not cover it. The only `Channel.TTE` caller is `widgets/thinking.py:621` (CHROME).
- **D-7.** Three colour interpolators outside `animation.py` remain: `widgets/nameplate.py:34` `_lerp_hex` (truncates with `int()`, where `lerp_color` rounds), `widgets/thinking.py:116` `_interpolate_rgb`, and `color_utils.py:68` `_lerp_hex`. M-7 applies to new code only until a change migrates them.
- **D-8.** The CHROME status bar has a second motion opt-out outside M-1. `_animations_enabled_check` (`app_utils.py:67`) reads `NO_ANIMATIONS` and `REDUCE_MOTION` into `app._animations_enabled` (`app.py:527`), and `app.py:529` seeds `app._reduced_motion` from `HERMES_REDUCED_MOTION` before the chokepoint runs. `HintBar._shimmer_start` (`status_bar.py:488-494`) checks that flag and the `reduced-motion` CSS class but calls no gate. `_start_stream_anim` (`status_bar.py:792-805`) checks only `_animations_enabled`. Both bypass gate and budget checks, but `AnimationClock` suppresses their decoration callbacks under reduced motion (`animation.py:524-533`, `:720-721`). The streaming label's clock-less `set_interval` fallback (`status_bar.py:805`) lacks that protection (source inference; runtime behavior unverified).
- **D-9.** CHROME callers diverge from the M-2 protocol. `services/spinner.py:120`, `widgets/thinking.py:621`, and `widgets/nameplate.py:530` query without registering, so the spinner shimmer never counts in `_active`. The nameplate registers `SHIMMER` (`nameplate.py:204`) and then queries it again at `:530`, so with `/anim budget 1` its own entry denies its next tick. `nameplate.py:261` calls `should_animate_widget` on a nameplate that `hermes.tcss` hides by design, although its render feeds `TitledRule` (`nameplate.py:195`); the zero-area rule can then deny the restart after reduced motion turns off (inferred from source, not run).
- **D-10.** Startup playback in the repository-root `cli.py` consumes frames with `app.set_interval(1.0 / DISPLAY_FPS, _tick)` (`cli.py:6812`) at the rate `_get_startup_text_effect_config` returns (default 60, clamped to Textual `MAX_FPS`). The interval is on the loop, outside `FRAME_POLICY`, unregistered, and outside the ILTIMER gate scope, which covers only `hermes_cli/tui/` (`tests/tui/_gate_scope.py:14`).
- **D-11.** The transcript window reconcile pass breaks M-9 rule 4. Its pass end runs two full screen layouts per `_geometry_update` and two in `restore_anchor` without a yield, and generation 2 garbage collections add about 28 ms each. Untraced, the largest frame gap in the cold 160×48 active-bash benchmark is 66.8–94.5 ms (`specs/transcript-query-scaling-verification/thq-d8-20261020/SUMMARY.md`, `thq-d11-20261020/SUMMARY.md`). THQ-D13 and THQ-D14 in the THQ spec own the fixes.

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

- **0.7 (2026-10-24)** — user-approved STREAM owner extension names the planned
  `StreamPresentation` coordinator and its library spec. Host policy and
  archive duties retain their owners. Existing M-2, M-3, M-6, and M-8 clauses
  keep their meaning. A focused review on 2026-10-24 finds one LOW scope
  ambiguity and clarifies the separate archive and demo policy services.
  The library spec's owner extension record holds the review evidence.
  Status stays `DRAFT (REVIEWED)`; this review covers only the v0.7 extension
  and library boundary. This amendment authorizes no code.

- **0.6 (2026-10-20)** — user-approved new clause M-9 (layout on geometry events, paint every frame, no batch hold or work unit longer than one frame), proposed 2026-10-19 in `specs/2026-10-18-transcript-query-scaling-spec.md` (THQ-D15). D-11 records the reconcile pass end as a current violation. Not reviewed; status stays `DRAFT (REVIEWED)` for 0.5 content. User-approved correction 2026-10-20: M-9 rule 4 cites THQ-D6 for the accepted frame gap and no longer copies its value.

- **0.5 (2026-10-16)** — user-approved amendment from `specs/2026-10-16-startup-tte-timing-spec.md` (STT-1): M-3 names `_get_startup_text_effect_config` as the owner of the startup generation and playback rate. The 0.4 review did not cover this sentence. Status stays `DRAFT (REVIEWED)`.
- **0.4 (2026-10-16)** — user-authorized scoped review of BANNER, CHROME, the TIER table, M-1 to M-3, M-5, M-7, FM-M-6, and drift; pass results live in `specs/2026-10-16-streaming-text-effects-plan.md` (motion concept review record). The TIER table lists callers, not fixed members, and records the run-time budget. BANNER owners add the TTE service, preview, and `cli.py` startup decision. Config cells in the BANNER, OVERLAY, and CHROME rows use key paths instead of line numbers. M-1 names three sources and two exceptions; M-2 states per-channel registration; M-3 names the clock entry points, splits widget and app timers, and limits the exemption to off-loop producers; M-5 names the skin `DESIGN.md` path; M-7 applies to new call sites. FM and drift spec paths point at `specs/archive/`. D-5 closed; D-6 to D-10 added. Pass 3 corrects D-8's reduced-motion inference and aligns SEN with M-7's existing-interpolator allowance; fresh pass 4 finds zero issues in scope. Status is `DRAFT (REVIEWED)` at the user's request.
- **0.3 (2026-10-16)** — user-approved group B amendment (SEC-1): the STREAM row names `_EFFECT_MAP` and the effect parameter schema in `stream_effects.py` as owners of effect names and parameters, and stops copying the name list. M-6 no longer lists `flash`, which reads no parameter. Status stays DRAFT.
- **0.2 (2026-10-16)** — user-approved group A amendments from the streaming text-effects series: M-6 frame-aware catch-up (SEP-1), STREAM owner table and archive presentation group (SEA-1, SER-2), new M-8 elapsed-time/frame-demand contract (SER-3). The SEC-1 parameter owner stays unrecorded until group B approval. Status stays DRAFT.
- **0.1 (2026-10-10)** — initial DRAFT. Frame declared from the code as of commit `2354ca202`: LAYER × TIER × TRIGGER, invariants M-1 to M-7, failure modes FM-M-1 to FM-M-6, drift D-1 to D-5. No code change proposed.
